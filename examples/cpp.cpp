#include <iostream>
using namespace std;

int main() {
    int sum = 0;

    // for loop: add 1..5
    for (int i = 1; i <= 5; i++) {
        sum += i;
        cout << "i = " << i << ", running sum = " << sum << endl;
    }

    // while loop: count down
    int n = 3;
    while (n > 0) {
        cout << "n = " << n << endl;
        n--;
    }

    // do-while loop: runs at least once
    int x = 10;
    do {
        cout << "x = " << x << endl;
        x++;
    } while (x < 10);

    return 0;
}
