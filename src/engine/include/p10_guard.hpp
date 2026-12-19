#pragma once
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <string>

namespace p10 {
using Clock = std::chrono::steady_clock;
inline int opt(const char *key,int fallback,int low,int high) {
    const char *s=std::getenv(key);
    if (!s||!*s) return fallback;
    char *end=nullptr;
    const long n=std::strtol(s,&end,10);
    return end!=s && *end==0 && n>=low && n<=high ? int(n):fallback;
}
inline int mode(){static const int n=opt("STRATA_P10_MTP",0,0,2);return n;}
inline int isolate(){static const int n=opt("STRATA_P10_ISOLATE",0,0,3);return n;}
inline int timeout(){static const int n=opt("STRATA_P10_TIMEOUT_MS",5000,1000,30000);return n;}
inline int64_t ms_now(){return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now().time_since_epoch()).count();}

// Single serial --serve path. The existing watchdog also checks this deadline
// in case a HIP call itself blocks instead of returning hipErrorNotReady.
enum class Phase : int {idle,prepare,adapt_post,adapt_done,launch,record,query};
inline const char *phase_name(Phase p){
    switch(p){
        case Phase::prepare:return "prepare";
        case Phase::adapt_post:return "adapt-join";
        case Phase::adapt_done:return "adapt-fence";
        case Phase::launch:return "launch";
        case Phase::record:return "event-record";
        case Phase::query:return "event-query";
        default:return "idle";
    }
}
struct Marker {
    std::atomic<int64_t> expires{0},pos{0};
    std::atomic<int> width{0},step{0};
    std::atomic<Phase> phase{Phase::idle};
    // Only a single decoding thread writes a marker. Never arm it for prefill.
    void arm(int64_t p,int T,int j,Phase stage) {
        pos.store(p,std::memory_order_relaxed); width.store(T,std::memory_order_relaxed);
        step.store(j,std::memory_order_relaxed); phase.store(stage,std::memory_order_relaxed);
        expires.store(ms_now()+timeout()+1500,std::memory_order_release);
    }
    void off(){expires.store(0,std::memory_order_release);}
    bool expired(char *msg,size_t size,int64_t now=ms_now()) const {
        auto d=expires.load(std::memory_order_acquire);
        if(!d||now<d)return false;
        std::snprintf(msg,size,"P10 deadline phase=%s pos=%lld T=%d j=%d mode=%d timeout_ms=%d",
            phase_name(phase.load()),(long long)pos.load(),width.load(),step.load(),mode(),timeout());
        return expires.load(std::memory_order_acquire)==d;
    }
};
inline Marker watch;
// An upload is recorded by the dedicated worker. Only the serial decode
// thread publishes this pointer, and only for the current window.
inline thread_local void *upload_event=nullptr;
struct Link {
    explicit Link(void* event){upload_event=event;}
    ~Link(){upload_event=nullptr;}
    Link(const Link&)=delete;
};
struct Scope {
    Scope(int64_t p,int T,int j,Phase phase){watch.arm(p,T,j,phase);}
    ~Scope(){watch.off();}
    Scope(const Scope&)=delete;
};
struct Result{
    int code;
    uint32_t polls;
    int64_t us;
    bool timed_out;
    bool ok()const{return code==0&&!timed_out;}
};
// No device reset, retries or host-output interpretation after a timeout.
// Query the recorded completion event at a bounded rate. Check time even
// if the event API itself is slow. The watchdog covers a blocked query.
template<class Query, class Relax>
inline Result poll(Query query,Relax relax,int pending,Clock::time_point start,int limit_ms){
    auto deadline=start+std::chrono::milliseconds(limit_ms);
    uint32_t n=0;
    for(;;){
        int rc=int(query());++n;
        const auto now=Clock::now();
        if(rc!=pending || now>=deadline)
            return {rc,n,std::chrono::duration_cast<std::chrono::microseconds>(now-start).count(),rc==pending};
        for(int i=0;i<32;++i)relax();
        if((n&255)==0)std::this_thread::yield();
    }
}
inline bool valid(int token,float prob,int64_t vocab,bool need_prob) {
    return token>=0 && token<vocab && (!need_prob || (std::isfinite(prob) && prob>=0.0f && prob<=1.0001f));
}
inline std::string detail(const char* op, int64_t pos,int T,int a,int j,bool cp,Result r,const char *why) {
    char msg[512];
    std::snprintf(msg,sizeof(msg),"P10 MTP %s pos=%lld T=%d a=%d j=%d coupled=%d mode=%d isolate=%d hip=%d polls=%u us=%lld %s",
       op,(long long)pos,T,a,j,int(cp),mode(),isolate(),r.code,r.polls,(long long)r.us,why);
    return msg;
}
} // namespace p10
namespace p10 {
inline thread_local bool direct_run=false;
struct DirectRun {
    DirectRun(){direct_run=true;}
    ~DirectRun(){direct_run=false;}
};
}
