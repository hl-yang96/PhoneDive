package org.phonedive.android;

import android.graphics.Typeface;
import android.text.*;
import android.text.style.*;
import java.util.regex.*;

/** Small local Markdown presentation. Never loads images or executes rich content. */
final class AnswerText {
    private static final Pattern INLINE=Pattern.compile("\\*\\*([^\\n]+?)\\*\\*|`([^`\\n]+)`");
    static CharSequence render(String source){
        SpannableStringBuilder out=new SpannableStringBuilder();
        String[] lines=source.split("\\n",-1);
        for(int index=0;index<lines.length;index++){
            String line=lines[index];boolean heading=line.matches("^#{1,6}\\s+.*");
            if(heading)line=line.replaceFirst("^#{1,6}\\s+","");
            line=line.replaceFirst("^\\s*[-*]\\s+","• ");
            int start=out.length();Matcher match=INLINE.matcher(line);int cursor=0;
            while(match.find()){
                out.append(line,cursor,match.start());int mark=out.length();boolean code=match.group(2)!=null;
                out.append(code?match.group(2):match.group(1));
                out.setSpan(code?new TypefaceSpan("monospace"):new StyleSpan(Typeface.BOLD),mark,out.length(),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                if(code)out.setSpan(new BackgroundColorSpan(Design.SOFT),mark,out.length(),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                cursor=match.end();
            }
            out.append(line,cursor,line.length());
            if(heading && out.length()>start){out.setSpan(new StyleSpan(Typeface.BOLD),start,out.length(),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);out.setSpan(new RelativeSizeSpan(1.12f),start,out.length(),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);}
            if(index<lines.length-1)out.append('\n');
        }
        return out;
    }
}
