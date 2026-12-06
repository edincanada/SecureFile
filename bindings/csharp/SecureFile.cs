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

using System;
using System.Runtime.InteropServices;
using System.Text;

namespace SecureFileLib
{
    public sealed class SecureFileException : Exception
    {
        public int Code { get; }
        public SecureFileException(int code, string message) : base(message) { Code = code; }
    }
    public sealed class SecureFile
    {
#if IOS || __IOS__
        private const string Library = "__Internal";
#else
        private const string Library = "securefile";
#endif
        private static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
        [StructLayout(LayoutKind.Sequential)]
        private struct Buffer { public IntPtr Data; public UIntPtr Length; }
        [DllImport(Library, CallingConvention = CallingConvention.Cdecl)] private static extern uint sf_abi_version();
        [DllImport(Library, CallingConvention = CallingConvention.Cdecl)] private static extern void sf_buffer_free(Buffer buffer);
        [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
        private static extern int sf_read([MarshalAs(UnmanagedType.LPUTF8Str)] string root,
            [MarshalAs(UnmanagedType.LPUTF8Str)] string ns, [MarshalAs(UnmanagedType.LPUTF8Str)] string path,
            out Buffer output, out Buffer error);
        [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
        private static extern int sf_write([MarshalAs(UnmanagedType.LPUTF8Str)] string root,
            [MarshalAs(UnmanagedType.LPUTF8Str)] string ns, [MarshalAs(UnmanagedType.LPUTF8Str)] string path,
            [In] byte[] data, UIntPtr length, out Buffer error);
        private readonly string root, ns;
        public SecureFile(string root, string namespaceId)
        {
            this.root = Checked(root); ns = Checked(namespaceId);
            if (sf_abi_version() != 1) throw new NotSupportedException("Unsupported SecureFile ABI");
        }
        private static string Checked(string value)
        {
            if (value == null) throw new ArgumentNullException(nameof(value));
            if (value.IndexOf('\0') >= 0) throw new ArgumentException("Embedded NUL");
            Utf8.GetByteCount(value); // Reject malformed surrogate pairs.
            return value;
        }
        private static byte[] Copy(Buffer buffer)
        {
            int len = checked((int)buffer.Length.ToUInt64());
            byte[] data = new byte[len];
            if (len != 0) Marshal.Copy(buffer.Data, data, 0, len);
            return data;
        }
        private static void Check(int code, Buffer error)
        {
            if (code != 0) throw new SecureFileException(code, Utf8.GetString(Copy(error)));
        }
        public byte[] ReadBytes(string path)
        {
            int code = sf_read(root, ns, Checked(path), out Buffer output, out Buffer error);
            try { Check(code, error); return Copy(output); }
            finally { sf_buffer_free(output); sf_buffer_free(error); }
        }
        public void WriteBytes(string path, byte[] data)
        {
            if (data == null) throw new ArgumentNullException(nameof(data));
            int code = sf_write(root, ns, Checked(path), data, new UIntPtr((uint)data.Length), out Buffer error);
            try { Check(code, error); } finally { sf_buffer_free(error); }
        }
        public string ReadAll(string path)
        {
            byte[] bytes = ReadBytes(path);
            try { return Utf8.GetString(bytes); }
            finally { Array.Clear(bytes, 0, bytes.Length); }
        }
        public void WriteAll(string path, string text)
        {
            byte[] bytes = Utf8.GetBytes(text);
            try { WriteBytes(path, bytes); } finally { Array.Clear(bytes, 0, bytes.Length); }
        }
    }
}
