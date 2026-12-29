# Android PDA 构建与接入

安装 JDK 17 和 Android SDK 35，配置 JAVA_HOME 和 ANDROID_HOME。在项目根目录打开 PowerShell。

```powershell
Set-Location android
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug
```

调试包位于 `android/app/build/outputs/apk/debug/app-debug.apk`。仅在测试终端安装调试包。正式分发使用独立签名和受信任的内网 HTTPS 证书。

1. 在管理端绑定测试终端，配置工序、设备和已发布模板。
2. 在 PDA 上填写与服务端 `INSPECTION_QR_BASE` 一致的 HTTPS 根地址，使用终端凭据和巡检账号登录。
3. 扫描测试设备码，核对设备、模板及标准。提交一条记录，在管理端核对回执和巡检流水。
4. 语音输入为可选功能。启用前在真机上验证麦克风权限、识别效果和手动输入。

[部署手册](deployment.md) · [管理手册](admin.md)
