#include <stdio.h>

int main() {
    int sum = 0;

    /* for loop: add 1..5 */
    for (int i = 1; i <= 5; i++) {
        sum += i;
        printf("i = %d, running sum = %d\n", i, sum);
    }

    /* while loop: count down */
    int n = 3;
    while (n > 0) {
        printf("n = %d\n", n);
        n--;
    }

    /* do-while loop: runs at least once */
    int x = 10;
    do {
        printf("x = %d\n", x);
        x++;
    } while (x < 10);

    return 0;
}
