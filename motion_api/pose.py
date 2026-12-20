"""Model-independent, versioned VRM humanoid pose protocol and adapters."""
import math
from fastapi import HTTPException

BONES = ('hips','leftUpperLeg','rightUpperLeg','spine','leftLowerLeg','rightLowerLeg','chest','leftFoot','rightFoot','upperChest','leftToes','rightToes','neck','leftShoulder','rightShoulder','head','leftUpperArm','rightUpperArm','leftLowerArm','rightLowerArm','leftHand','rightHand')
ARDY_BONES = tuple(b for b in BONES if b not in ('leftToes','rightToes'))
OPTIONAL = tuple(side+finger+segment for side in ('left','right') for finger in ('Thumb','Index','Middle','Ring','Little') for segment in (('Metacarpal','Proximal','Distal') if finger=='Thumb' else ('Proximal','Intermediate','Distal'))) + ('leftEye','rightEye','jaw')

BODY_BONES = frozenset(BONES)
ARDY_REQUIRED = frozenset(ARDY_BONES)
ALLOWED_BONES = BODY_BONES.union(OPTIONAL)

def vector(v,n,limit):
    if not isinstance(v,list) or len(v)!=n:
        raise ValueError('Invalid pose vector')
    result = []
    for x in v:
        if type(x) not in (float,int) or abs(x)>limit or not math.isfinite(x):
            raise ValueError('Invalid pose vector')
        result.append(float(x))
    return result

def quat(v):
    q=vector(v,4,1.01); norm=math.hypot(*q)
    if abs(norm-1)>.01: raise ValueError('Expected unit quaternion xyzw')
    return [x/norm for x in q]

def rotations(value, required):
    if not isinstance(value,dict) or not required<=value.keys() or not ALLOWED_BONES.issuperset(value):
        raise ValueError('Invalid humanoid bone set')
    return {k:quat(v) for k,v in value.items()}

def offset(value):
    v=vector(value,3,10)
    if not -.9<=v[1]<=2: raise ValueError('Invalid hipsOffset height')
    return v

def legacy_pose(value):
    if not isinstance(value,dict) or set(value)!={'rotations','hipsOffset'}: raise ValueError('Expected rotations and hipsOffset')
    return {'rotations':rotations(value['rotations'],ARDY_REQUIRED),'hipsOffset':offset(value['hipsOffset'])}

def ardy_pose(value, *, validated=False):
    # Only bypass validation for poses already checked by frame() or resolve().
    p=value if validated else legacy_pose(value)
    return {'rotations':{b:p['rotations'][b][:] for b in ARDY_BONES},'hipsOffset':p['hipsOffset'][:]}

def frame(value):
    if not isinstance(value,dict) or set(value)!={'type','seq','time','rotations','hipsOffset','positions'} or value['type']!='pose': raise ValueError('Invalid pose frame')
    seq=value['seq']; t=value['time']
    if type(seq) is not int or not 0<=seq<2**53 or type(t) not in (int,float) or not 0<=t<=1e10 or not math.isfinite(t): raise ValueError('Invalid frame clock')
    p=legacy_pose({'rotations':value['rotations'],'hipsOffset':value['hipsOffset']})
    if not BODY_BONES<=p['rotations'].keys(): raise ValueError('22 body rotations required')
    pos=value['positions']
    if not isinstance(pos,dict) or not BODY_BONES<=pos.keys() or not ALLOWED_BONES.issuperset(pos): raise ValueError('22 named joint positions required')
    return {**p,'seq':seq,'time':float(t),'positions':{b:vector(pos[b],3,10000) for b in pos}}

def resolve(store, explicit, session_id):
    try:
        if explicit is not None: return legacy_pose(explicit)
        if session_id is not None:
            if store is None:raise HTTPException(409,'Pose sessions unavailable')
            return store.latest(session_id)
        return None
    except ValueError as e: raise HTTPException(422,str(e)) from e
