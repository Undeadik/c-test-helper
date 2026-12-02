#include "fixed.h"

void fixed_init(FixedVector *vector)
{
    vector->used = 0;
}

int fixed_append(FixedVector *vector, int value)
{
    if (vector->used == sizeof vector->items / sizeof vector->items[0]) {
        return -2;
    }
    vector->items[vector->used++] = value;
    return 0;
}

int fixed_remove(FixedVector *vector, int *out)
{
    if (vector->used == 0) {
        return -1;
    }
    *out = vector->items[--vector->used];
    return 0;
}

size_t fixed_count(const FixedVector *vector)
{
    return vector->used;
}

int fixed_at(const FixedVector *vector, size_t index, int *out)
{
    if (index >= vector->used) {
        return -1;
    }
    *out = vector->items[index];
    return 0;
}

void fixed_dispose(FixedVector *vector)
{
    vector->used = 0;
}
