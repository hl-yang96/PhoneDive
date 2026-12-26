package org.phonedive.android;

import android.content.Context;
import android.net.Uri;
import java.io.*;
import java.util.zip.*;

/** User-selected export destination; screen evidence stays private by default. */
final class Diagnostics {
    static void export(Context context,Uri uri){
        new Thread(()->{
            File temp=new File(context.getCacheDir(),"PhoneDive-debug.zip");
            try{
                PhoneService service=PhoneService.instance;
                boolean ready=service!=null && service.runner.exportTrace(temp);
                if(!ready){
                    try(ZipOutputStream zip=new ZipOutputStream(new FileOutputStream(temp))){
                        directory(zip,new File(context.getFilesDir(),"action-traces"),"");
                    }
                }
                try(OutputStream out=context.getContentResolver().openOutputStream(uri,"w");InputStream in=new FileInputStream(temp)){
                    if(out==null)throw new IOException("missing destination");byte[] bytes=new byte[65536];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);
                }
                Runner.publish("诊断包已导出，包含精确前后帧与动作记录");
            }catch(Exception error){Runner.publish("诊断导出未完成，请重试（"+error.getClass().getSimpleName()+"）");}
            finally{temp.delete();}
        },"PhoneDive-export").start();
    }
    private static void directory(ZipOutputStream zip,File root,String path) throws IOException {
        File[] files=root.listFiles();if(files==null)return;
        for(File file:files){String name=path+file.getName();if(file.isDirectory())directory(zip,file,name+"/");
            else if(!name.endsWith(".tmp")){zip.putNextEntry(new ZipEntry(name));try(InputStream in=new FileInputStream(file)){byte[] bytes=new byte[65536];int n;while((n=in.read(bytes))!=-1)zip.write(bytes,0,n);}zip.closeEntry();}}
    }
}
