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

#pragma once
#include "securefile.h"
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

class SecureFileError : public std::runtime_error {
public:
    const int code;
    SecureFileError(int code, const std::string& message) : std::runtime_error(message), code(code) {}
};
class SecureFile {
    struct Buffer {
        sf_buffer value{nullptr, 0};
        Buffer() = default;
        Buffer(const Buffer&) = delete;
        Buffer& operator=(const Buffer&) = delete;
        ~Buffer() { sf_buffer_free(value); }
        std::string text() const {
            return value.len ? std::string(reinterpret_cast<const char*>(value.data), value.len) : std::string();
        }
    };
    const std::string root_, namespace_;
    static const char* checked(const std::string& text) {
        if (text.find('\0') != std::string::npos) throw std::invalid_argument("embedded NUL in string");
        return text.c_str();
    }
    static void check(int code, const Buffer& err) {
        if (code != SF_OK) throw SecureFileError(code, err.text());
    }
public:
    SecureFile(std::string root, std::string namespaceId) : root_(std::move(root)), namespace_(std::move(namespaceId)) {
        checked(root_); checked(namespace_);
        if (sf_abi_version() != 1) throw std::runtime_error("Unsupported SecureFile ABI");
    }
    void writeBytes(const std::string& path, const uint8_t* bytes, size_t length) const {
        Buffer err;
        check(sf_write(root_.c_str(), namespace_.c_str(), checked(path), bytes, length, &err.value), err);
    }
    void writeBytes(const std::string& path, const std::vector<uint8_t>& bytes) const { writeBytes(path, bytes.data(), bytes.size()); }
    void writeAll(const std::string& path, const std::string& text) const {
        writeBytes(path, reinterpret_cast<const uint8_t*>(text.data()), text.size());
    }
    std::string readAll(const std::string& path) const {
        Buffer out, err;
        check(sf_read(root_.c_str(), namespace_.c_str(), checked(path), &out.value, &err.value), err);
        return out.text(); // std::string contains bytes; no UTF-8 validation.
    }
    std::vector<uint8_t> readBytes(const std::string& path) const {
        Buffer out, err;
        check(sf_read(root_.c_str(), namespace_.c_str(), checked(path), &out.value, &err.value), err);
        return out.value.len ? std::vector<uint8_t>(out.value.data, out.value.data + out.value.len) : std::vector<uint8_t>();
    }
};
