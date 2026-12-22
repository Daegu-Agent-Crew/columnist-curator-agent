plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.daegu.curator"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.daegu.curator"
        minSdk = 26 // java.util.Base64 · java.time
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
    }
}

// 런타임 의존성 없음: 플랫폼 WebView·SQLite·HttpURLConnection·org.json 만 쓴다.
dependencies {
    testImplementation("junit:junit:4.13.2")
    // android.jar 의 org.json 은 JVM 단위 테스트에서 빈 껍데기라 실제 구현을 넣는다.
    testImplementation("org.json:json:20240303")
    testImplementation("org.robolectric:robolectric:4.13")
}
