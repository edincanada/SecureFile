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

#include <CoreFoundation/CoreFoundation.h>
#include <Security/Security.h>
#include <stdint.h>
#include <string.h>

static OSStatus read_key(CFMutableDictionaryRef query, uint8_t *out) {
    CFDictionarySetValue(query, kSecReturnData, kCFBooleanTrue);
    CFTypeRef value = NULL;
    OSStatus status = SecItemCopyMatching(query, &value);
    CFDictionaryRemoveValue(query, kSecReturnData);
    if (status == errSecSuccess) {
        if (value && CFGetTypeID(value) == CFDataGetTypeID() && CFDataGetLength((CFDataRef)value) == 32)
            memcpy(out, CFDataGetBytePtr((CFDataRef)value), 32);
        else status = errSecDecode;
    }
    if (value) CFRelease(value);
    return status;
}

// Never replace a key: concurrent first-time callers converge on the item that won SecItemAdd.
int32_t sf_apple_master(const char *service, const uint8_t *candidate, int32_t create, uint8_t *out) {
    CFStringRef name = CFStringCreateWithCString(NULL, service, kCFStringEncodingUTF8);
    CFMutableDictionaryRef query = CFDictionaryCreateMutable(NULL, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (!name || !query) { if (name) CFRelease(name); if (query) CFRelease(query); return errSecAllocate; }
    CFDictionarySetValue(query, kSecClass, kSecClassGenericPassword);
    CFDictionarySetValue(query, kSecAttrService, name);
    CFDictionarySetValue(query, kSecAttrAccount, CFSTR("wrapping-key-v1"));
    CFDictionarySetValue(query, kSecUseDataProtectionKeychain, kCFBooleanTrue);
    CFDictionarySetValue(query, kSecAttrSynchronizable, kCFBooleanFalse);
    OSStatus status = read_key(query, out);
    if (status == errSecItemNotFound && create) {
        CFDataRef key = CFDataCreate(NULL, candidate, 32);
        if (!key) { status = errSecAllocate; goto done; }
        CFDictionarySetValue(query, kSecAttrAccessible, kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly);
        CFDictionarySetValue(query, kSecValueData, key);
        status = SecItemAdd(query, NULL);
        CFDictionaryRemoveValue(query, kSecAttrAccessible);
        CFDictionaryRemoveValue(query, kSecValueData);
        CFRelease(key);
        if (status == errSecSuccess) memcpy(out, candidate, 32);
        else if (status == errSecDuplicateItem) status = read_key(query, out);
    }
done:
    CFRelease(query); CFRelease(name); return (int32_t)status;
}
