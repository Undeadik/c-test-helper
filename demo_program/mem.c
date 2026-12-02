#include <stdio.h>

static int read_value(int *value)
{
    return scanf("%d", value) == 1;
}

int main(void)
{
    int first, second;
    if (!read_value(&first) || !read_value(&second)) {
        fputs("Expected two integers\n", stderr);
        return 1;
    }
    printf("first=%d\nsecond=%d\n", first, second);
    return 0;
}
