"""Fugue output node. Upstream sampling is unchanged; export existing segment MP4s."""
import json,re,shutil,subprocess
from pathlib import Path
import folder_paths

class FugueDirectorDelivery:
    @classmethod
    def INPUT_TYPES(cls):return {'required':{'report':('STRING',{}),'prefix':('STRING',{}),'merge':('BOOLEAN',{'default':False})}}
    RETURN_TYPES=();OUTPUT_NODE=True;FUNCTION='deliver';CATEGORY='Fugue/Director'
    def deliver(self,report,prefix,merge=False):
        output=Path(folder_paths.get_output_directory()).resolve()
        if not re.fullmatch(r'fugue/[a-f0-9]{32}',prefix):raise ValueError('Invalid private output prefix')
        target=output/prefix/'exports';target.mkdir(parents=True,exist_ok=True);files=[]
        matched=re.search(r'Segment mp4 export dir: (.+)',report)
        if matched:
            source=Path(matched[1].strip()).resolve()
            if not source.is_relative_to(output):raise ValueError('Unexpected segment export path')
            for p in sorted(source.glob('*.mp4')):
                q=target/p.name;shutil.copyfile(p,q);files.append(q)
        videos=[]
        if merge:
            final=[p for p in files if re.fullmatch(r'seg_\d+\.mp4',p.name)]
            if not final:final=[p for p in files if re.fullmatch(r'seg_\d+_pre\.mp4',p.name)]
            if not final:raise RuntimeError('没有可交付的分段 MP4，请检查上游导出报告')
            listing=target/'concat.txt';listing.write_text(''.join("file '"+p.name+"'\n" for p in final))
            merged=target/'selected-segments.mp4'
            subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy','-movflags','+faststart',str(merged)],check=True,capture_output=True)
            videos.append(merged)
        videos+=files
        return {'ui':{'videos':[{'filename':p.name,'subfolder':str(p.parent.relative_to(output)),'type':'output'} for p in videos],'text':[report]}}

NODE_CLASS_MAPPINGS={'FugueDirectorDelivery':FugueDirectorDelivery}
