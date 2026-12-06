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
