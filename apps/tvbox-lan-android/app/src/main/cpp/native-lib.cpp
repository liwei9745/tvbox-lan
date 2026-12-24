#include <jni.h>
#include <cstring>
#include <cstdlib>
#include <pthread.h>
#include <unistd.h>
#include <android/log.h>

namespace node { int Start(int argc, char* argv[]); }

static int pipe_stdout[2];
static int pipe_stderr[2];
static const char* ADBTAG = "NODEJS-MOBILE";

static void* thread_stderr_func(void*) {
    ssize_t n; char buf[2048];
    while ((n = read(pipe_stderr[0], buf, sizeof buf - 1)) > 0) {
        if (buf[n - 1] == '\n') --n;
        buf[n] = 0;
        __android_log_write(ANDROID_LOG_ERROR, ADBTAG, buf);
    }
    return nullptr;
}

static void* thread_stdout_func(void*) {
    ssize_t n; char buf[2048];
    while ((n = read(pipe_stdout[0], buf, sizeof buf - 1)) > 0) {
        if (buf[n - 1] == '\n') --n;
        buf[n] = 0;
        __android_log_write(ANDROID_LOG_INFO, ADBTAG, buf);
    }
    return nullptr;
}

static int start_redirecting_stdout_stderr() {
    setvbuf(stdout, nullptr, _IONBF, 0);
    pipe(pipe_stdout);
    dup2(pipe_stdout[1], STDOUT_FILENO);
    setvbuf(stderr, nullptr, _IONBF, 0);
    pipe(pipe_stderr);
    dup2(pipe_stderr[1], STDERR_FILENO);
    pthread_t t;
    if (pthread_create(&t, nullptr, thread_stdout_func, nullptr) != 0) return -1;
    pthread_detach(t);
    if (pthread_create(&t, nullptr, thread_stderr_func, nullptr) != 0) return -1;
    pthread_detach(t);
    return 0;
}

extern "C" JNIEXPORT jint JNICALL
Java_com_liwei9745_tvboxlan_NodeBridge_startNodeWithArguments(JNIEnv* env, jobject, jobjectArray arguments) {
    if (!arguments) return -2;
    jsize n = env->GetArrayLength(arguments);
    int size = 0;
    for (jsize i = 0; i < n; ++i) {
        jstring js = (jstring)env->GetObjectArrayElement(arguments, i);
        const char* u = env->GetStringUTFChars(js, nullptr);
        size += (int)strlen(u) + 1;
        env->ReleaseStringUTFChars(js, u);
        env->DeleteLocalRef(js);
    }
    char* buf = (char*)calloc((size_t)size, 1);
    if (!buf) return -3;
    char** argv = (char**)calloc((size_t)n, sizeof(char*));
    if (!argv) { free(buf); return -4; }
    char* p = buf;
    for (jsize i = 0; i < n; ++i) {
        jstring js = (jstring)env->GetObjectArrayElement(arguments, i);
        const char* u = env->GetStringUTFChars(js, nullptr);
        size_t l = strlen(u);
        memcpy(p, u, l);
        argv[i] = p;
        p += l + 1;
        env->ReleaseStringUTFChars(js, u);
        env->DeleteLocalRef(js);
    }
    if (start_redirecting_stdout_stderr() == -1) {
        __android_log_write(ANDROID_LOG_ERROR, ADBTAG, "Could not redirect stdout/stderr to logcat");
    }
    int rc = node::Start((int)n, argv);
    __android_log_print(ANDROID_LOG_INFO, ADBTAG, "node::Start returned %d", rc);
    free(argv);
    free(buf);
    return rc;
}
