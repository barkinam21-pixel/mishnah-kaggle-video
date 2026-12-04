import json
import pathlib
import tempfile
import unittest

from acceptance import mismatch_hint
import file_tasks
import flexible


class RepairFeedbackTest(unittest.TestCase):
    def test_removed_duplicates_are_reported_without_revealing_values(self):
        actual = "sensitive-one\nsensitive-two\n"
        expected = "sensitive-one\nsensitive-two\nsensitive-one\n"
        self.assertEqual(
            mismatch_hint(actual, expected),
            "duplicate lines were removed; keep and count each required occurrence",
        )

    def test_other_missing_lines_do_not_report_deduplication(self):
        self.assertEqual(mismatch_hint("oak\n", "oak\npine\n"), "too few output lines")

    def test_extra_text_before_result_is_reported_without_values(self):
        self.assertEqual(mismatch_hint("sensitive-previous-prefix count=0\n","count=0\n"),
                         "unexpected leading text; write only the required output")

    def test_independent_failure_reaches_repair_before_model_verdict(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            db=flexible.connect(root/'tasks.sqlite3')
            try:
                task=file_tasks.submit(db,'Preserve repeated lines.',{'input.txt':'oak\noak\n','note.txt':'?'})
                calls=[]
                def ask(phase,data):
                    calls.append(phase)
                    if phase=='plan':
                        return 'Preserve each occurrence.'
                    if phase=='verify':
                        raise AssertionError('A model verdict must not overrule passed independent cases')
                    if phase=='repair':
                        self.assertIn('duplicate lines were removed',data['previous']['error'])
                    source='print(2)' if phase=='repair' else 'print(1)'
                    return json.dumps({'edits':{'main.py':source},'steps':['main.py'],
                                       'outputs':['main.py','input.txt','note.txt']})
                def execute(files,steps,exports,timeout):
                    text='oak\noak\n' if files['main.py']=='print(2)' else 'oak\n'
                    return {'main.py':files['main.py'],'input.txt':text,'note.txt':'?'}
                def accept(outputs):
                    if outputs['input.txt']!='oak\noak\n':
                        raise ValueError(mismatch_hint(outputs['input.txt'],'oak\noak\n'))
                    return {'count':1}
                result=file_tasks.run(db,task,ask,root,'test',coding_executor=execute,acceptance_check=accept)
                self.assertEqual(result['phase'],'passed')
                self.assertEqual(calls,['plan','implement','repair'])
                self.assertEqual(result['history'][-1]['independent_acceptance'],{'count':1})
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
