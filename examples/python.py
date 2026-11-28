def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)
for number in [1, 2, 3, 4, 5]:
    print(number, factorial(number))
