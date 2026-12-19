import numpy as np
import torch
from comfy_extras.nodes_camera_trajectory import ray_condition

class FugueCamera:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required':{'matrices':('STRING',{}),'width':('INT',{'min':64,'max':896}),'height':('INT',{'min':64,'max':896}),'fov':('FLOAT',{'min':10.,'max':110.})}}
    RETURN_TYPES=('WAN_CAMERA_EMBEDDING',)
    FUNCTION='embed'
    CATEGORY='Fugue'
    def embed(self,matrices,width,height,fov):
        import json
        poses=np.asarray(json.loads(matrices),dtype=np.float64)
        if poses.shape!=(81,4,4) or not np.isfinite(poses).all():raise ValueError('Invalid camera path')
        poses=poses@np.diag([1,-1,-1,1])
        poses=np.linalg.inv(poses[0])@poses
        poses[:,:3,3]/=max(1.,np.linalg.norm(poses[:,:3,3],axis=1).max()/2.)
        focal=.5*height/np.tan(np.deg2rad(fov)/2)
        K=torch.tensor([focal,focal,width*.5,height*.5],dtype=torch.float32).expand(1,81,4)
        rays=ray_condition(K,torch.from_numpy(poses).float()[None],height,width,device='cpu')[0]
        rays=torch.cat((rays[:1].expand(3,-1,-1,-1),rays))
        return (rays.reshape(21,4,height,width,6).permute(4,1,0,2,3).reshape(1,24,21,height,width).contiguous(),)
NODE_CLASS_MAPPINGS={'FugueCamera':FugueCamera}
