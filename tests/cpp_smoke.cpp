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

#include "securefile.hpp"
#include <cassert>
#include <cstdlib>
#include <cstring>
// Test-only mock C ABI: wrapper plumbing, NOT cryptography.
static std::string stored;
static int allocs = 0;
static void fill(sf_buffer* b, const std::string& s) {
    b->len = s.size(); b->data = s.empty() ? nullptr : static_cast<uint8_t*>(std::malloc(s.size()));
    if (b->data) { std::memcpy(b->data,s.data(),s.size()); ++allocs; }
}
extern "C" uint32_t sf_abi_version() { return 1; }
extern "C" int32_t sf_write(const char*,const char*,const char*,const uint8_t* d,size_t n,sf_buffer* e) {
    *e={nullptr,0}; stored = n ? std::string(reinterpret_cast<const char*>(d),n) : std::string(); return 0;
}
extern "C" int32_t sf_read(const char*,const char*,const char* p,sf_buffer* o,sf_buffer* e) {
    *o={nullptr,0}; *e={nullptr,0};
    if (std::string(p)=="missing") { fill(e,"missing file"); return SF_IO; }
    fill(o,stored); return 0;
}
extern "C" void sf_buffer_free(sf_buffer b) { if (b.data) { std::free(b.data); --allocs; } }
int main() {
    SecureFile lib("/private","com.example");
    std::string data("hello\0world",11); lib.writeAll("a",data); assert(lib.readAll("a")==data);
    lib.writeBytes("a",std::vector<uint8_t>{0,255}); assert((lib.readBytes("a")==std::vector<uint8_t>{0,255}));
    lib.writeAll("a",""); assert(lib.readAll("a").empty());
    try { lib.readAll("missing"); assert(false); } catch (const SecureFileError& e) { assert(e.code==SF_IO); }
    assert(allocs==0);
}
