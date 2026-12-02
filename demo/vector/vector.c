#include "vector.h"

#include <stdint.h>
#include <stdlib.h>

struct Vector {
    int *items;
    size_t length;
    size_t capacity;
};

Vector *vector_create(void)
{
    Vector *vector = malloc(sizeof *vector);
    if (vector != NULL) {
        *vector = (Vector){0};
    }
    return vector;
}

size_t vector_size(const Vector *vector)
{
    return vector->length;
}

int vector_push(Vector *vector, int value)
{
    if (vector->length == vector->capacity) {
        if (vector->capacity > SIZE_MAX / sizeof *vector->items / 2) {
            return -1;
        }
        size_t capacity = vector->capacity ? vector->capacity * 2 : 1;
        int *items = realloc(vector->items, capacity * sizeof *items);
        if (items == NULL) {
            return -1;
        }
        vector->items = items;
        vector->capacity = capacity;
    }
    vector->items[vector->length++] = value;
    return 0;
}

int vector_get(const Vector *vector, size_t index, int *out)
{
    if (index >= vector->length) {
        return -1;
    }
    *out = vector->items[index];
    return 0;
}

int vector_pop(Vector *vector, int *out)
{
    if (vector->length == 0) {
        return -1;
    }
    *out = vector->items[--vector->length];
    return 0;
}

void vector_destroy(Vector *vector)
{
    if (vector != NULL) {
        free(vector->items);
        free(vector);
    }
}
