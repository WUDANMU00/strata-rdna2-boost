// Serial drafter only. This code is inside MtpDrafter::draft; the original
// coupled sampling, graph bodies, output layout and probability policy remain.
        using namespace p10;
        const int64_t cell=p+a;
        static const bool once = []{
            std::fprintf(stderr,"P10 guarded draft mode=%d isolate=%d timeout_ms=%d\n",mode(),isolate(),timeout());
            return true;
        }();
        (void)once;
        // ev_step_[0] belongs to this device and this drafter. This path
        // excludes force_on_ (pipeline support) and chain_live_.
        auto& done=ev_step_[0];
        const bool direct=mode()==2;
        float pj=0;
        for(int j=0;j<max_steps;++j){
            if(j && !(chain_rule_ ? chain_rule_(j-1,pj) : (min_p<=0.0f || pj>=min_p))) break;
            progress_at("P10 MTP: submit",j);
            Scope scope(cell,T,j,Phase::launch);
            const auto begin=Clock::now();
            auto fail=[&](const char *op,Result r,const char *why) {
                err=p10::detail(op,cell,T,a,j,cp,r,why);
                std::fprintf(stderr,"%s\n",err.c_str());std::fflush(stderr);
                return false;
            };
            auto api_error=[&](const char *op,cudaError_t code){
                const auto elapsed=std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-begin).count();
                return fail(op,{int(code),0,elapsed,false},cudaGetErrorString(code));
            };
            if(!done) {
                auto rc=cudaEventCreateWithFlags(&done,cudaEventDisableTiming);
                if(rc!=cudaSuccess)return api_error("event-create",rc);
            }
            if(!j && upload_event){
                auto rc=cudaStreamWaitEvent(cs_,static_cast<cudaEvent_t>(upload_event),0);
                if(rc!=cudaSuccess)return api_error("wait-upload",rc);
                static const bool logged=[]{
                    std::fprintf(stderr,"P10 upload dependency active before MTP graph\n");
                    return true;
                }();
                (void)logged;
            }
            if(direct){
                // No graph capture or replay on this diagnostic path.
                DirectRun run;
                if(!(j==0 ? capture_round(T,cp,err) : capture_step(j,cp,err))){
                    const std::string cause=err;
                    return fail("direct",{0,0,0,false},cause.c_str());
                }
                auto rc=cudaPeekAtLastError();
                if(rc!=cudaSuccess)return api_error("direct-launch",rc);
            }else{
                auto graph=j==0 ? (cp?round_exec_c_[T]:round_exec_[T]) : (cp?step_exec_c_[j]:step_exec_[j]);
                auto rc=cudaGraphLaunch(graph,cs_);
                if(rc!=cudaSuccess)return api_error("graph-launch",rc);
            }
            watch.phase.store(Phase::record,std::memory_order_relaxed);
            auto rc=cudaEventRecord(done,cs_);
            if(rc!=cudaSuccess)return api_error("event-record",rc);
            // One checked WDDM submit hint, then query only the event.
            rc=cudaStreamQuery(cs_);
            if(rc!=cudaSuccess && rc!=cudaErrorNotReady)return api_error("submit",rc);
            prefetch_ple(j==0?tokens[a]:drafts[j-1]);
            progress_at("P10 MTP: fence",j);
            watch.phase.store(Phase::query,std::memory_order_relaxed);
            auto result=poll([&]{return cudaEventQuery(done);},[]{strata_cpu_pause();},
                             int(cudaErrorNotReady),begin,timeout());
            if(!result.ok())
                return fail("event-query",result,result.timed_out?"TIMEOUT":cudaGetErrorString((cudaError_t)result.code));
            strata_load_fence();
            const int token=((volatile int32_t*)h_out_)[j];
            pj=((volatile float*)h_prob_)[j];
            if(!valid(token,pj,n_vocab_,true))
                return fail("output",result,"missing or invalid token/probability after completion");
            drafts[j]=token;
            if(probs)probs[j]=pj;
            ++n;
            if(result.us>=250000)
                std::fprintf(stderr,"%s\n",p10::detail("slow",cell,T,a,j,cp,result,"completed").c_str());
        }
        if(chain_rule_ && n>=max_steps)(void)chain_rule_(n-1,pj);
        if(n)prefetch_ple(drafts[n-1]);
        if(g_mp.on){g_mp.collect(n);if(g_mp.n[0]%300==0)g_mp.report();}
