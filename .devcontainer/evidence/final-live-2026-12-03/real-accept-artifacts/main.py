def main():
    with open('input.txt', 'r') as file:
        content = file.read()
    with open('input.txt', 'w') as file:
        file.write(content.upper())

if __name__ == '__main__':
    main()