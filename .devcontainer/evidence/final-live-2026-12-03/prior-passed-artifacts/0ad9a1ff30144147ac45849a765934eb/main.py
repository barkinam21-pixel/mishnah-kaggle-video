import parser

# Read input.txt and parse integers
with open('input.txt', 'r') as f:
    content = f.read()

# Parse the content and get sorted distinct integers
integers = parser.parse(content)

# Write back sorted integers to input.txt (comma-separated, no spaces)
with open('input.txt', 'w') as f:
    f.write(','.join(map(str, integers)))

# Calculate count and sum of squares
n = len(integers)
squares_sum = sum(x ** 2 for x in integers)

# Update note.txt with CSV summary
with open('note.txt', 'w') as f:
    f.write(f'count={n};sum_squares={squares_sum}')