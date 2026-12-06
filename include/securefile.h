#ifndef SECUREFILE_H
#define SECUREFILE_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* All strings are NUL-terminated UTF-8. Inputs must be valid for the call and not
   alias output structs. root must be an existing, application-private directory.
   Output structs must be distinct, writable, and not own a previous allocation.
   err may be NULL. On return, free each non-null result exactly once with
   sf_buffer_free; never use free(), delete, or a different library instance.
   Error message bytes are UTF-8, NOT NUL-terminated. Returned plaintext is
   zeroed on free, best effort. No API requires global handle management. */
typedef struct sf_buffer { uint8_t *data; size_t len; } sf_buffer;
typedef enum sf_status {
    SF_OK=0, SF_INVALID=1, SF_IO=2, SF_KEYSTORE=3, SF_AUTH=4, SF_FORMAT=5,
    SF_TOO_LARGE=6, SF_UTF8=7, SF_UNSUPPORTED=8, SF_INTERNAL=9
} sf_status;
uint32_t sf_abi_version(void);
int32_t sf_read(const char *root, const char *namespace_id, const char *path, sf_buffer *out, sf_buffer *err);
int32_t sf_write(const char *root, const char *namespace_id, const char *path, const uint8_t *data, size_t len, sf_buffer *err);
void sf_buffer_free(sf_buffer buffer);
#ifdef __cplusplus
}
#endif
#endif
