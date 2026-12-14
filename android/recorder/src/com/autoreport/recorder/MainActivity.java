package com.autoreport.recorder;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.List;

/**
 * 첫 화면: 연결 상태, 다가오는 회의, 지금 녹음 시작·종료, 다시 받기.
 * PC 허브가 USB(adb)로 url·user·pass 를 넘겨 설정한다(사용자가 입력할 것 없음).
 */
public class MainActivity extends Activity {
    private TextView status;
    private LinearLayout list;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Notify.channels(this);
        applyConfig(getIntent());
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad, pad, pad);
        TextView title = new TextView(this);
        title.setText("회의 녹음");
        title.setTextSize(24);
        root.addView(title);
        status = new TextView(this);
        status.setTextSize(14);
        status.setPadding(0, pad / 2, 0, pad);
        root.addView(status);
        LinearLayout buttons = new LinearLayout(this);
        buttons.setOrientation(LinearLayout.HORIZONTAL);
        buttons.addView(button("지금 녹음", v -> startActivity(new Intent(this, RecordActivity.class)
                .setAction(RecordActivity.START).putExtra("id", "manual").putExtra("name", "회의"))));
        buttons.addView(button("녹음 종료", v -> startActivity(new Intent(this, RecordActivity.class)
                .setAction(RecordActivity.STOP).putExtra("id", "manual"))));
        buttons.addView(button("다시 받기", v -> refresh(true)));
        root.addView(buttons);
        TextView head = new TextView(this);
        head.setText("다가오는 회의·방문");
        head.setTextSize(16);
        head.setPadding(0, pad, 0, pad / 2);
        root.addView(head);
        list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        root.addView(list);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(root);
        setContentView(scroll);
        Sync.scheduleJob(this);
        refresh(true);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (applyConfig(intent)) refresh(true);
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh(false);
    }

    private boolean applyConfig(Intent in) {
        if (in == null) return false;
        String url = in.getStringExtra("url");
        String user = in.getStringExtra("user");
        String pass = in.getStringExtra("pass");
        if (url == null || user == null || pass == null || !url.startsWith("https://")) return false;
        Store.saveConfig(this, url, user, pass);
        in.removeExtra("pass");
        return true;
    }

    private Button button(String label, android.view.View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(label);
        b.setOnClickListener(l);
        b.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        return b;
    }

    private void refresh(boolean network) {
        render("");
        if (!network) return;
        new Thread(() -> {
            String err = Sync.fetch(getApplicationContext());
            runOnUiThread(() -> render(err));
        }).start();
    }

    private void render(String err) {
        if (status == null) return;
        long synced = Store.prefs(this).getLong("synced_at", 0);
        String lastErr = Store.prefs(this).getString("last_error", "");
        StringBuilder s = new StringBuilder();
        s.append(Store.configured(this) ? "연결됨" : "설정 전 (PC 허브가 USB로 넣어 줍니다)");
        if (synced > 0) s.append(" · 마지막으로 받음 ").append(Store.hhmm(synced));
        s.append(RecordService.isRecording() ? "\n지금 녹음 중" : "");
        if (!err.isEmpty()) s.append("\n").append(err);
        if (!lastErr.isEmpty()) s.append("\n").append(lastErr);
        status.setText(s.toString());
        list.removeAllViews();
        List<Store.Meeting> ms = Store.meetings(this);
        long now = System.currentTimeMillis();
        int shown = 0;
        for (Store.Meeting m : ms) {
            if (m.end < now) continue;
            TextView t = new TextView(this);
            t.setText(Store.hhmm(m.start) + "  " + m.name + ("visit".equals(m.kind) ? "  (방문)" : ""));
            t.setTextSize(15);
            t.setPadding(0, 8, 0, 8);
            list.addView(t);
            shown++;
        }
        if (shown == 0) {
            TextView t = new TextView(this);
            t.setText("예정된 회의가 없습니다. 허브 챗이나 텔레그램에 \"내일 오후 2시 주간 회의\"처럼 넣으세요.");
            t.setGravity(Gravity.START);
            list.addView(t);
        }
    }
}
