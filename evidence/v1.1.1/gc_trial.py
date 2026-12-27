"""One optional local GC diagnosis, outside the standard acceptance commands."""
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path.cwd()
if not __debug__ or not (root/'instance.json').is_file():
    raise SystemExit("Use an already owned, isolated LAB instance with assertions enabled")
marker=json.loads((root/'instance.json').read_text())
assert os.environ['CH_RUNTIME_ROOT']==str(root) and os.environ['CLIMB_INSTANCE']==root.name
assert root.parent.name=='.run' and marker['schema']=='ch11_'+root.name
assert not any(name.startswith(('SPRING_', 'COMPOSE_','CLIMBHUB_MODEL_KEY')) for name in os.environ)
assert not {'JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS','SERVER_PORT'}.intersection(os.environ)
assert os.environ['CLIMBHUB_MODEL_MODE']=='offline' and os.environ['CLIMB_LAB']=='true'
sys.path.insert(0,str(root/'experiments'))
from nodes import demo, instances, ensure_lab
from bench import db

assert sys.argv[1:] in (['g1'],['serial'])
ensure_lab()
assert db("SELECT COUNT(*) FROM lab_switches")=='0'
assert db("SELECT COUNT(*) FROM sale_events WHERE status<>'DONE'")=='0'
collector='UseG1GC' if sys.argv[1]=='g1' else 'UseSerialGC'
for name in reversed(list(instances.values())):
    demo['stop']([name])
    options=(f'-XX:+{collector} -XX:ActiveProcessorCount=2 -Xms256m -Xmx512m -XX:TieredStopAtLevel=1 '
             f'-Xlog:gc,safepoint:file=.run/{name}-gc.log:utctime,uptimemillis:filecount=3,filesize=4M')
    print(name,options,flush=True)
    os.environ['JAVA_TOOL_OPTIONS']=options
    try:
        demo['start'](name)
    finally:
        del os.environ['JAVA_TOOL_OPTIONS']
    with (root/'.run'/(name+'-gc.log')).open() as f:
        assert ('Using G1' if collector=='UseG1GC' else 'Using Serial') in f.readline()
demo['prepare_reads']()
ensure_lab()
# Preserve the same seven request kinds, intensity, pacing and strict assertions.
os.environ['JAVA_TOOL_OPTIONS']=f'-XX:+{collector} -XX:ActiveProcessorCount=2 -Xms256m -Xmx512m -XX:TieredStopAtLevel=1'
print('CLIMB_SOAK_SECONDS',os.environ.get('CLIMB_SOAK_SECONDS','900'),flush=True)
sys.exit(subprocess.call([sys.executable,'experiments/soak.py']))
