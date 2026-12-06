fn main() {
    let os = std::env::var("CARGO_CFG_TARGET_OS").unwrap();
    match os.as_str() {
        "ios" | "macos" => {
            println!("cargo:rerun-if-changed=platform/apple.c");
            cc::Build::new().file("platform/apple.c").compile("sf_apple");
            println!("cargo:rustc-link-lib=framework=Security");
            println!("cargo:rustc-link-lib=framework=CoreFoundation");
        }
        "windows" => {
            println!("cargo:rerun-if-changed=platform/windows.c");
            cc::Build::new().file("platform/windows.c").compile("sf_windows");
            println!("cargo:rustc-link-lib=crypt32");
        }
        _ => {}
    }
}
