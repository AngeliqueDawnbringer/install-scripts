"""Pure local commissioning plan: exact reviewed registration template.
No host reads, subprocesses, writes or actual apply.
"""
import hashlib,re
SOURCE_REGISTRAR_SHA='0081bc6412648b15b6d2411afb8ccbbc676f17c8700df331b3689735bd87d961'
SOCKET_DIR='/run/dawn-edge-fixture-allocator'
class Hold(Exception):pass
def need(ok,r):
 if not ok:raise Hold(r)
def sha(b):return hashlib.sha256(b).hexdigest()
def incumbent(image):
 need(type(image) is str and re.fullmatch(r'sha256:[a-f0-9]{64}',image) is not None,'RUNNER_IMAGE')
 # Exact output of reviewed registration-only V2 with independently observed
 # current account identities. Not generic YAML or caller supplied fragments.
 return f'''services:
  runner:
    image: "{image}"
    pull_policy: never
    container_name: drone1-edge
    user: "1001:1001"
    working_dir: /home/runner
    group_add: ["1002"]
    mem_limit: 4g
    restart: unless-stopped
    init: true
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    environment:
      HOME: /home/runner
      DOCKER_HOST: unix:///run/dawn-engine/docker.sock
    entrypoint: ["/bin/bash","./run.sh"]
    volumes:
      - home:/home/runner
      - /srv/dawn-image-build/socket:/run/dawn-engine:ro
volumes:
  home:
    name: drone1-edge-home
'''.encode()
def proposed(image):
 old=incumbent(image);line=b'      - /srv/dawn-image-build/socket:/run/dawn-engine:ro\n'
 need(old.count(line)==1,'TEMPLATE_INVARIANT')
 return old.replace(line,line+f'      - {SOCKET_DIR}:{SOCKET_DIR}:ro\n'.encode())
def plan(raw,image,container):
 """Inputs already authenticated by owner-local Docker inspect and held
 root-owned nofollow source. No provider/ambient env trust."""
 need(type(raw) is bytes and raw==incumbent(image),'INCUMBENT_NOT_REVIEWED_TEMPLATE')
 need(type(container) is str and re.fullmatch('[a-f0-9]{64}',container),'RUNNER_CONTAINER')
 after=proposed(image)
 return {'schema':'edge-fixture-compose-local-plan-v1','registrar_sha256':SOURCE_REGISTRAR_SHA,'current_sha256':sha(raw),'proposed_sha256':sha(after),'container':container,'image':image,'added_read_only_mount':SOCKET_DIR+':'+SOCKET_DIR+':ro','other_changes':False,'installation_authorized':False},after
def exact_local_confirmation(plan_record,*,observed_hash,current_hash,answer,quiet_window_verified):
 """A later trusted owner-local operator adapter supplies actual tty answer
 and independently established quiet window. Pure validator only, no grant."""
 need(type(plan_record) is dict and plan_record.get('schema')=='edge-fixture-compose-local-plan-v1','PLAN')
 need(observed_hash==current_hash==plan_record.get('current_sha256'),'INCUMBENT_HASH_CHANGED')
 need(answer=='YES','OWNER_DECLINED')
 need(quiet_window_verified is True,'QUIET_WINDOW_NOT_VERIFIED')
 # This is local confirmation evidence, not execution/release authority.
 return {'schema':'edge-fixture-compose-local-confirmation-v1','current_sha256':current_hash,'proposed_sha256':plan_record['proposed_sha256'],'owner_confirmed':True,'installation_authorized':False}
