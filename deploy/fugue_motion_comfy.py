"""Fixed loader for Fugue-owned, verified PNG depth sequences only."""
import re
from pathlib import Path
import numpy as np
from PIL import Image
import torch
import folder_paths

class FugueLoadDepthSequence:
    @classmethod
    def INPUT_TYPES(cls):return {'required':{'folder':('STRING',),'count':('INT',{'default':124,'min':5,'max':365}),'width':('INT',{'default':864,'min':32,'max':1344}),'height':('INT',{'default':480,'min':32,'max':1344})}}
    RETURN_TYPES=('IMAGE',);FUNCTION='load';CATEGORY='Fugue/motion'
    def load(self,folder,count,width,height):
        if not re.fullmatch(r'fugue-motion-[a-f0-9]{32}',folder):raise ValueError('Invalid Fugue input directory')
        base=Path(folder_paths.get_input_directory()).resolve();path=(base/folder).resolve()
        if not path.is_relative_to(base):raise ValueError('Input outside sandbox')
        frames=[]
        for i in range(1,count+1):
            file=path/f'{i:05d}.png'
            if file.is_symlink():raise ValueError('Symbolic links are not allowed')
            with Image.open(file) as image:
                if image.size!=(width,height) or image.format!='PNG':raise ValueError('Control dimensions do not match')
                frames.append(torch.from_numpy(np.asarray(image.convert('RGB'),dtype=np.float32).copy()/255.))
        return (torch.stack(frames),)

NODE_CLASS_MAPPINGS={'FugueLoadDepthSequence':FugueLoadDepthSequence}
NODE_DISPLAY_NAME_MAPPINGS={'FugueLoadDepthSequence':'Fugue verified depth sequence'}
