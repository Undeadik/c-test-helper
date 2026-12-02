#ifndef DEMO_FIXED_H
#define DEMO_FIXED_H

#include <stddef.h>

typedef struct {
    int items[8];
    size_t used;
} FixedVector;

void fixed_init(FixedVector *vector);
int fixed_append(FixedVector *vector, int value);
int fixed_remove(FixedVector *vector, int *out);
size_t fixed_count(const FixedVector *vector);
int fixed_at(const FixedVector *vector, size_t index, int *out);
void fixed_dispose(FixedVector *vector);

#endif
