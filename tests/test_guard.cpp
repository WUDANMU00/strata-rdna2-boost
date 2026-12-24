// Exercise the shipping draft branch with deterministic HIP completion and fault injection.
#include "p10_guard.hpp"
#include "strata/spec/window_rule.hpp"
#include <cassert>
#include <functional>
#include <cstring>
using cudaError_t=int;using cudaEvent_t=void*;
constexpr int cudaSuccess=0,cudaErrorNotReady=600,cudaEventDisableTiming=1;
void strata_cpu_pause(){std::atomic_signal_fence(std::memory_order_seq_cst);}
void strata_load_fence(){std::atomic_thread_fence(std::memory_order_acquire);}
void progress_at(const char*,int){}
void prefetch_ple(int){}
auto cudaGetErrorString(int rc){return rc==719?"launch failure":"pending";}
struct Prof{bool on=false;int n[1];void collect(int){} void report(){}}g_mp;
enum Fault{OK,DEPENDENCY,CREATE,LAUNCH,RECORD,SUBMIT,QUERY,PENDING,BAD_TOKEN,NAN_PROB,MISSING,OUT_OF_RANGE};
struct Draft {
    int T=3,a=2,p=4096,tokens[4]{1,2,3,4},max_steps=4,cs_=0,ev_step_[4]{};
    int tier=1;
    float eff_tau=0;
    int round_exec_c_[2][5]{},round_exec_[2][5]{},step_exec_c_[2][5]{},step_exec_[2][5]{};
    int h_out_[4]{40,41,42,43},drafts[4]{-1,-1,-1,-1},n_vocab_=100,n=0;
    float h_prob_[4]{.9f,.8f,.7f,.5f},out[4]{},*probs=out,min_p=.5f;
    bool cp=false;
    int launches=0,queries=0;
    std::string err;
    Fault f;
    std::function<bool(int,float)> chain_rule_;
    explicit Draft(Fault type=OK):f(type){}
    int cudaEventCreateWithFlags(int *o,int){*o=1;return f==CREATE?719:0;}
    int cudaGraphLaunch(int,int){assert(p10::mode()==1);++launches;return f==LAUNCH?719:0;}
    bool capture_round(int,bool,int t,std::string&){assert(p10::direct_run && t==tier);++launches;return true;}
    bool capture_step(int j,bool,int t,std::string&){assert(launches==j);return capture_round(0,false,t,err);}
    int cudaPeekAtLastError(){return f==LAUNCH?719:0;}
    int waits=0;
    int cudaStreamWaitEvent(int,void *ev,int){assert(launches==0 && ev);++waits;return f==DEPENDENCY?719:0;}
    int cudaEventRecord(int,int){return f==RECORD?719:0;}
    int cudaStreamQuery(int){return f==SUBMIT?719:cudaErrorNotReady;}
    int cudaEventQuery(int){
        ++queries;
        if(f==PENDING || (queries%2))return cudaErrorNotReady;
        if(f==QUERY && launches==2)return 719;
        if(f==BAD_TOKEN)h_out_[0]=100;
        if(f==MISSING)h_out_[0]=-1;
        if(f==NAN_PROB)h_prob_[0]=NAN;
        if(f==OUT_OF_RANGE)h_prob_[0]=1.5f;
        return cudaSuccess;
    }
    bool run(){
#include "p10_draft.inc"
        return true;
    }
};
int main(int argc,char**argv){
    _putenv_s("STRATA_P10_TIMEOUT_MS","1000");
    _putenv_s("STRATA_P10_MTP",argc>1?argv[1]:"1");
    Draft d;assert(d.run() && d.n==4 && d.drafts[3]==43 && d.queries==8 && d.probs[2]==.7f);
    Draft e;e.cp=true;e.h_prob_[1]=.49f;assert(e.run() && e.n==2 && e.drafts[2]==-1);
    Draft z;z.min_p=0;z.probs=nullptr;z.h_prob_[0]=0;assert(z.run() && z.n==4);
    Draft edge;edge.max_steps=1;assert(edge.run() && edge.n==1);
    int count=0;
    Draft c;c.chain_rule_=[&](int j,float){++count;return j<1;};assert(c.run() && c.n==2 && count==2);
    Draft c2;count=0;c2.chain_rule_=[&](int,float){++count;return true;};assert(c2.run() && c2.n==4 && count==4);
    int ev=1;
    {p10::Link link(&ev);Draft dep;assert(dep.run() && dep.waits==1 && dep.launches==4);
        Draft broken(DEPENDENCY);assert(!broken.run() && !broken.launches && !broken.n && broken.err.find("hip=719")!=std::string::npos);}
    assert(!p10::upload_event);
    for(auto f:{CREATE,LAUNCH,RECORD,SUBMIT,QUERY,PENDING,BAD_TOKEN,NAN_PROB,MISSING,OUT_OF_RANGE}){
        Draft b(f);auto now=p10::ms_now();assert(!b.run());
        if(f<=QUERY) assert(b.err.find("hip=719")!=std::string::npos);
        if(f==PENDING)assert(p10::ms_now()-now>=999 && p10::ms_now()-now<2500 && b.err.find("TIMEOUT")!=std::string::npos);
        assert(b.n==(f==QUERY?1:0) && b.drafts[b.n]==-1);
        assert(!p10::watch.expires && !p10::direct_run);
    }
    char msg[256];auto& w=p10::watch;
    {p10::Scope scope(8192,3,0,p10::Phase::query);assert(!w.expired(msg,sizeof msg));assert(w.expired(msg,sizeof msg,p10::ms_now()+2600));assert(strstr(msg,"pos=8192"));}
    assert(!w.expired(msg,sizeof msg,p10::ms_now()+5000));
    printf("PASS mode=%d 7 valid paths, 11 injected faults, watchdog arm/off\n",p10::mode());
}
