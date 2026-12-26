package org.phonedive.android;

import android.content.Context;
import android.os.SystemClock;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;

/** Bounded on-device timing only: no prompts, transcripts, images or credentials. */
final class RuntimeStats {
    private static final Set<String> KINDS=new HashSet<>(Arrays.asList("capture","capture_error","stream_start","stream_stop","motion","gesture","observed","send","proposal","receipt","flash_request","flash_first_delta","flash_usage","dispatch","answer","question","error","session_stop","microphone_closed","audio_backpressure","listening","model_config"));
    private static final String[] FIELDS={"tree_ms","screenshot_ms","elapsed","elapsed_ms","request","lane","op","applied","rejection","frame_seq","model","output","tokens","cached","reason","image_w","image_h","display_w","display_h","nodes","encode_ms","provider","thinking","frame_w","frame_h","target_x","target_y","duration_ms","source","age_ms","capture_id","rejection_detail"};
    private static final ExecutorService writer=Executors.newSingleThreadExecutor(r->{Thread t=new Thread(r,"PhoneDive-timing");t.setDaemon(true);return t;});
    static void event(Context context,String kind,JSONObject fields){
        if(!KINDS.contains(kind))return;
        try {
            JSONObject row=new JSONObject().put("t_ms",SystemClock.elapsedRealtime()).put("kind",kind);
            if(fields!=null)for(String key:FIELDS)if(fields.has(key))row.put(key,fields.get(key));
            byte[] bytes=(row.toString()+"\n").getBytes(java.nio.charset.StandardCharsets.UTF_8);
            File file=new File(context.getFilesDir(),"performance.jsonl");
            writer.execute(()->{try{boolean append=file.length()<262144;try(FileOutputStream out=new FileOutputStream(file,append)){out.write(bytes);}}catch(Exception ignored){}});
        }catch(Exception ignored){}
    }
}
