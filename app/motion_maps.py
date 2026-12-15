import cv2, json, sys
import numpy as np
from pathlib import Path

links='neck-armR neck-armL armR-elbowR elbowR-handR armL-elbowL elbowL-handL neck-legR legR-kneeR kneeR-footR neck-legL legL-kneeL kneeL-footL neck-nose nose-eyeR eyeR-earR nose-eyeL eyeL-earL'.split()
colors=[tuple(map(int,p)) for p in cv2.cvtColor(np.uint8([[[i*10,255,255] for i in range(18)]]),cv2.COLOR_HSV2BGR)[0]]
def render(folder,mode):
    cv2.setNumThreads(2)
    samples=(folder/'trajectory.jsonl').read_text().splitlines()
    frames=sorted((folder/'frames').glob('*.png'))
    if len(samples)!=len(frames):raise ValueError('控制帧与相机轨迹数量不一致')
    detector=cv2.createLineSegmentDetector()
    count=0
    for frame,row in zip(frames,samples):
        gray=cv2.imread(str(frame),0)
        h,w=gray.shape
        out=np.zeros((h,w,3),np.uint8)
        if mode=='pose':
            for points in json.loads(row)['people']:
                for i,link in enumerate(links):
                    a,b=link.split('-')
                    if a not in points or b not in points:continue
                    x,y=points[a],points[b]
                    if max(map(abs,x+y))>10*max(w,h):continue
                    cv2.line(out,x,y,colors[i],max(3,h//100),cv2.LINE_AA)
                    for pt in (x,y):cv2.circle(out,pt,max(3,h//105),colors[i],-1,cv2.LINE_AA)
        elif mode=='canny':
            out=cv2.Canny(cv2.GaussianBlur(gray,(3,3),0),12,32)
        elif mode=='lines':
            lines=detector.detect(gray)[0]
            if lines is not None:
                for x,y,u,v in np.rint(lines[:,0]).astype(int):
                    if np.hypot(x-u,y-v)>min(w,h)*.065:cv2.line(out,(x,y),(u,v),(255,255,255),2,cv2.LINE_AA)
        else:raise ValueError(mode)
        count+=int(out.any())
        if not cv2.imwrite(str(frame),out):raise OSError('无法写入控制图')
    if not count:raise ValueError('控制序列为空，请检查人物或建筑是否在镜头中')
if __name__=='__main__':render(Path(sys.argv[1]),sys.argv[2])
