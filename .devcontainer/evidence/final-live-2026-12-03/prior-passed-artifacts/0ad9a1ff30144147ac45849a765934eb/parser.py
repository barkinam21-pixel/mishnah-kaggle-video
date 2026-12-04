def parse(text):
    import re
    values = []
    for field in text.split('\n'):
        parts = field.split(',')
        for part in parts:
            match = re.match(r'^[+-]?\d+$', part.strip())
            if match:
                values.append(int(part.strip()))
    return sorted(set(values))