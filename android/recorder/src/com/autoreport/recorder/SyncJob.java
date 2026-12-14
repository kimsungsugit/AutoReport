package com.autoreport.recorder;

import android.app.job.JobParameters;
import android.app.job.JobService;

/** 15분마다 포털에서 회의 목록을 받아 온다. */
public class SyncJob extends JobService {
    @Override
    public boolean onStartJob(JobParameters params) {
        new Thread(() -> {
            String err = Sync.fetch(getApplicationContext());
            jobFinished(params, !err.isEmpty());
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;
    }
}
