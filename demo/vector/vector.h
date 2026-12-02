#ifndef DEMO_VECTOR_H
#define DEMO_VECTOR_H

#include <stddef.h>

typedef struct Vector Vector;

Vector *vector_create(void);
size_t vector_size(const Vector *vector);
int vector_push(Vector *vector, int value);
int vector_get(const Vector *vector, size_t index, int *out);
int vector_pop(Vector *vector, int *out);
void vector_destroy(Vector *vector);

#endif
