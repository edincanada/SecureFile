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

use securefile::SecureFile;
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = std::env::args_os().nth(1).ok_or("provide an absolute, app-private directory")?;
    std::fs::create_dir_all(std::path::Path::new(&root).join("relative"))?;
    let library = SecureFile::new(root,"com.example.demo")?;
    library.write_text("relative/encrypted_filename.encrypted.txt","This is confidential information.")?;
    assert_eq!(library.read_text("relative/encrypted_filename.encrypted.txt")?.as_str(),"This is confidential information.");
    println!("SecureFile roundtrip passed");
    Ok(())
}
