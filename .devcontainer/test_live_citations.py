"""Focused live-citation contract; no model, installation or runtime suite."""
import json
import unittest
import file_tasks
import local_planner

class CitationTests(unittest.TestCase):
    def test_all_offered_citations_are_exact_artifact_substrings(self):
        files={"input.txt":"HELLO WORLD","note.txt":"n","main.py":"print('unicode: שלום')\n"*12,"empty.txt":""}
        schema=local_planner.response_schema("verify",{"kind":"coding","files":files})
        options=schema["properties"]["evidence"]["items"]["anyOf"]
        self.assertEqual(len(options),3)
        for option in options:
            props=option["properties"]
            evidence={"file":props["file"]["const"],"contains":props["contains"]["const"]}
            self.assertEqual(file_tasks._verify(json.dumps({"satisfied":True,"evidence":[evidence]}),files),[evidence])
        with self.assertRaisesRegex(ValueError,"false evidence"):
            file_tasks._verify(json.dumps({"satisfied":True,"evidence":[{"file":"main.py","contains":"HELLO WORLD"}]}),files)
        with self.assertRaisesRegex(ValueError,"goal not satisfied"):
            file_tasks._verify('{"satisfied":false,"evidence":[]}',files)

if __name__=="__main__":
    unittest.main()
