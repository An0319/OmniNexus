fn main() {
    // release 打包必须带随包运行时：缺失直接让构建失败，避免产出「装完跑不起来」的安装包。
    println!("cargo:rerun-if-changed=resources/runtime-manifest.json");
    if std::env::var("PROFILE").as_deref() == Ok("release") {
        let manifest_dir =
            std::path::PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").unwrap_or_default());
        let resources = manifest_dir.join("resources");
        if !resources.join("python").join("python.exe").is_file()
            || !resources.join("runtime-manifest.json").is_file()
        {
            panic!(
                "随包运行时缺失（{}）：先在仓库根运行 python desktop/tools/prepare_runtime.py",
                resources.display()
            );
        }
    }
    tauri_build::build()
}
