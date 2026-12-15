"""Executed by Blender's Python; never accepts user scripts or blend imports."""
import json,math,sys
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
# Blender bundles its own Python without Pydantic. Geometry is passed as trusted
# expanded JSON by this fixed script; duplicate no package installation in Blender.
import importlib.util

def lerp(points,u):
    if len(points)==1:return points[0]
    t=u*(len(points)-1);i=min(len(points)-2,int(t));f=t-i
    return {k:points[i][k]*(1-f)+points[i+1][k]*f for k in ('x','y','z')}
def vec(p):return (p['x'],p['y'],p['z'])

def main():
    args=sys.argv[sys.argv.index('--')+1:];source,folder=map(Path,args[:2]);data=json.loads(source.read_text());geometry=json.loads((folder/'geometry.json').read_text());depth='--depth' in args
    if depth:(folder/'trajectory.jsonl').write_text('')
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    scene=bpy.context.scene;scene.render.engine='BLENDER_WORKBENCH'
    shading=scene.display.shading
    shading.light='STUDIO';shading.color_type='MATERIAL'
    shading.show_shadows=True;shading.shadow_intensity=.35
    shading.show_cavity=True;shading.cavity_type='BOTH'
    shading.show_specular_highlight=True;shading.show_object_outline=False
    shading.background_type='WORLD';scene.display.render_aa='8'
    scene.render.threads_mode='FIXED';scene.render.threads=4
    scene.world.color=(.65,.65,.65);scene.view_settings.view_transform='Standard'
    mat=bpy.data.materials.new('白模');mat.diffuse_color=(.78,.79,.81,1)
    if depth:
        scene.render.engine='BLENDER_EEVEE_NEXT';scene.render.film_transparent=False
        scene.view_settings.view_transform='Raw';scene.view_settings.look='None';scene.view_settings.exposure=0;scene.view_settings.gamma=1
        scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs['Color'].default_value=(0,0,0,1)
        mat.use_nodes=True;nodes=mat.node_tree.nodes;nodes.clear();links=mat.node_tree.links
        camera_depth=nodes.new('ShaderNodeCameraData');scale=nodes.new('ShaderNodeMath');scale.operation='MULTIPLY';scale.inputs[1].default_value=-1/float(args[3])
        offset=nodes.new('ShaderNodeMath');offset.operation='ADD';offset.inputs[1].default_value=1;offset.use_clamp=True
        emission=nodes.new('ShaderNodeEmission');out=nodes.new('ShaderNodeOutputMaterial')
        # Fixed across frames: (1-z/far)/(1+z/4), with increased near-field contrast.
        denominator=nodes.new('ShaderNodeMath');denominator.operation='MULTIPLY_ADD'
        denominator.inputs[1].default_value=.25;denominator.inputs[2].default_value=1
        divide=nodes.new('ShaderNodeMath');divide.operation='DIVIDE'
        links.new(camera_depth.outputs['View Z Depth'],denominator.inputs[0])
        links.new(camera_depth.outputs['View Z Depth'],scale.inputs[0])
        links.new(scale.outputs[0],divide.inputs[0]);links.new(denominator.outputs[0],divide.inputs[1])
        scale.inputs[1].default_value=-1/float(args[3])-.25
        links.new(divide.outputs[0],offset.inputs[0])
        links.new(offset.outputs[0],emission.inputs['Color']);links.new(emission.outputs[0],out.inputs['Surface'])
    def mesh(shape,size,at,parent=None):
        if shape=='sphere':bpy.ops.mesh.primitive_uv_sphere_add(segments=16,ring_count=8,radius=1)
        elif shape=='cylinder':bpy.ops.mesh.primitive_cylinder_add(vertices=20,radius=1,depth=1);bpy.context.object.rotation_euler[0]=math.pi/2
        else:bpy.ops.mesh.primitive_cube_add(size=1)
        obj=bpy.context.object;obj.parent=parent;obj.location=at
        if shape=='cylinder':obj.scale=(size[0],size[2],size[1])
        else:obj.scale=size
        obj.data.materials.append(mat);return obj
    def empty(name,parent=None,at=(0,0,0)):
        ob=bpy.data.objects.new(name,None);scene.collection.objects.link(ob);ob.parent=parent;ob.location=at;return ob
    # Convert the common Y-up scene into Blender Z-up with a rigid root basis.
    basis=empty('Y-up to Z-up');basis.rotation_euler[0]=math.pi/2
    def worldvec(p):return Vector((p['x'],-p['z'],p['y']))
    mesh('box',[60,.12,60],[0,-.12,0],basis)
    actors=[]
    for actor in data['objects']:
        root=empty(actor['name'],basis);root.scale=vec(actor['size']);joints=[];bones={}
        for part in geometry[actor['kind']]:
            parent=root
            if part['joint'] is not None:parent=empty(part['tag'],bones.get(part.get('parent'),root),part['joint']);bones[part['tag']]=parent;joints.append((part['tag'],parent))
            mesh(part['shape'],part['size'],part['at'],parent)
        if '--architecture' in args and actor['kind'] not in ('wall','door','box'):
            for child in root.children_recursive:child.hide_render=True
        actors.append((actor,root,joints))
    light_data=bpy.data.lights.new('柔光','AREA');light=bpy.data.objects.new('柔光',light_data);scene.collection.objects.link(light);light.location=(1,-4,10);light.rotation_euler=(Vector((0,0,0))-light.location).to_track_quat('-Z','Y').to_euler();light_data.energy=1800;light_data.shape='DISK';light_data.size=12
    camera_data=bpy.data.cameras.new('镜头');camera=bpy.data.objects.new('镜头',camera_data);scene.collection.objects.link(camera);scene.camera=camera;camera_data.lens_unit='FOV';camera_data.angle=math.radians(data['camera']['fov'])
    short=480 if data['resolution']=='480P' else 720;a,b=map(int,data['ratio'].split(':'));w,h=(round(short*a/b/2)*2,short) if a>=b else (short,round(short*b/a/2)*2)
    scene.render.resolution_x=w;scene.render.resolution_y=h;scene.render.resolution_percentage=100;scene.render.fps=data['fps'];scene.frame_start=1;scene.frame_end=data['duration']*data['fps'];scene.render.image_settings.file_format='PNG'
    if depth:scene.render.resolution_x=int(args[4]);scene.render.resolution_y=int(args[5]);scene.eevee.taa_render_samples=8
    # Match Three's vertical FOV; Blender's angle uses horizontal sensor fit.
    camera_data.sensor_fit='VERTICAL';camera_data.lens=camera_data.sensor_height/(2*math.tan(math.radians(data['camera']['fov'])/2))
    for frame in range(1,scene.frame_end+1):
        u=(frame-1)/max(1,scene.frame_end-1)
        for actor,root,joints in actors:
            position=lerp(actor['path'],u) if actor['path'] else actor['position'];root.location=vec(position);yaw=math.radians(actor['yaw'])
            if len(actor['path'])>1:
                aa=lerp(actor['path'],max(0,u-.001));bb=lerp(actor['path'],min(1,u+.001));dx=bb['x']-aa['x'];dz=bb['z']-aa['z']
                if abs(dx)+abs(dz)>.00001:yaw+=math.atan2(dx,dz)
            if actor['action']=='turn':yaw+=u*math.pi
            root.rotation_euler[1]=yaw;root.keyframe_insert(data_path='location',frame=frame);root.keyframe_insert(data_path='rotation_euler',frame=frame)
            swing=math.sin(u*data['duration']*7)*.45 if actor['action']=='walk' else 0
            for tag,joint in joints:
                v=swing if tag.endswith('L') else -swing
                joint.rotation_euler[0]=(-v*.78 if tag.startswith('arm') else v if tag.startswith('leg') else -.23-max(0,v)*.5 if tag.startswith('elbow') else max(0,v)*.72 if tag.startswith('knee') else -v-max(0,v)*.72 if tag.startswith('foot') else 0)
                joint.keyframe_insert(data_path='rotation_euler',frame=frame)
        camera.location=worldvec(lerp(data['camera']['path'],u));target=worldvec(lerp(data['camera']['targets'],u));direction=target-camera.location
        if direction.length<.01:direction=Vector((0,0,-1))
        camera.rotation_euler=direction.to_track_quat('-Z','Y').to_euler();camera.keyframe_insert(data_path='location',frame=frame);camera.keyframe_insert(data_path='rotation_euler',frame=frame)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scene.blend'))
    for frame in range(1,scene.frame_end+1):
        scene.frame_set(frame)
        if depth:
            from bpy_extras.object_utils import world_to_camera_view
            sample={'camera':list(map(list,camera.matrix_world)),'people':[]}
            for actor,root,joints in actors:
                if actor['kind']!='person':continue
                points={}
                for tag,joint in joints:
                    xyz=joint.matrix_world.translation
                    v=world_to_camera_view(scene,camera,xyz)
                    if v.z<=0:continue
                    ray=xyz-camera.location
                    hit,_,_,_,obj,_=scene.ray_cast(bpy.context.evaluated_depsgraph_get(),camera.location,ray.normalized(),distance=ray.length)
                    if hit and obj.parent:
                        parent=obj.parent
                        while parent and parent!=root:parent=parent.parent
                        if not parent:continue
                    if tag.startswith(('nose','eye')) and (camera.location-xyz).dot(root.matrix_world.to_3x3()@Vector((0,0,1)))<=0:continue
                    points[tag]=[round(v.x*scene.render.resolution_x),round((1-v.y)*scene.render.resolution_y)]
                sample['people'].append(points)
            with (folder/'trajectory.jsonl').open('a') as f:f.write(json.dumps(sample)+'\n')
        scene.render.filepath=str(folder/'frames'/f'{frame:05d}.png');bpy.ops.render.render(write_still=True)

if __name__=='__main__':main()
