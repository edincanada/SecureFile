/*
 * Copyright 2026 Ed Arvelaez
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <dpapi.h>
#include <stdint.h>
#include <string.h>

uint32_t sf_win_dpapi(int32_t protect, const uint8_t *data, uint32_t len,
                      const uint8_t *entropy, uint32_t entropy_len, uint8_t *out,
                      uint32_t capacity, uint32_t *written) {
    DATA_BLOB in = {len, (BYTE *)data}, extra = {entropy_len, (BYTE *)entropy}, result = {0, NULL};
    BOOL ok = protect ? CryptProtectData(&in, NULL, &extra, NULL, NULL, CRYPTPROTECT_UI_FORBIDDEN, &result)
                      : CryptUnprotectData(&in, NULL, &extra, NULL, NULL, CRYPTPROTECT_UI_FORBIDDEN, &result);
    DWORD error = ok ? ERROR_SUCCESS : GetLastError();
    if (!ok && error == 0) error = ERROR_INVALID_DATA;
    if (ok && (result.cbData > capacity || (!protect && result.cbData != 32))) error = ERROR_INVALID_DATA;
    if (error == ERROR_SUCCESS) { memcpy(out, result.pbData, result.cbData); *written = result.cbData; }
    if (result.pbData) { SecureZeroMemory(result.pbData, result.cbData); LocalFree(result.pbData); }
    return error;
}
