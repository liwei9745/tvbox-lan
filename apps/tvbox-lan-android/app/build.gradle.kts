apply(plugin = "com.android.application")
apply(plugin = "org.jetbrains.kotlin.android")
apply(plugin = "com.chaquo.python")

android {
    namespace = "com.liwei9745.tvboxlan"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.liwei9745.tvboxlan"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "0.2.0"
        ndk {
            abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64")
        }
        python {
            version = "3.12"
            buildPython("python3")
            pip {
                install("requests")
                install("beautifulsoup4")
                install("lxml")
                install("pillow")
                install("pycryptodome")
            }
        }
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
    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
}
