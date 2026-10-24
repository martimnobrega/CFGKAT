#include <stdio.h>

int compute_sum(int n, int threshold) {
    int total = 0;
    int i = 0;

    for (i = 0; i < n; i++) {
        if (i % 2 == 0) {
            total += i * 2;
        } else {
            total += i;
        }

        if (total > threshold) {
            break;
        }
    }

    return total;
}