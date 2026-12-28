"""Anonymous wall-clock samples for the private benchmark. Linux process counters are optional."""
from http.client import HTTPConnection
from pathlib import Path
from collections import Counter
import json
import os
import subprocess
import threading
import time
import redis

from bench import ROOT, connect, read, usage
from nodes import instances, metrics, demo

def micros():
    return time.time_ns()//1000


def process_ids():
    pids={name:demo['owned'](name) for name in ('backend','backend2','gateway','assistant')}
    pids['driver']=os.getpid()
    if Path('/proc/self/stat').is_file():
        # Never capture docker inspect configuration, command line, or environment.
        for name in ('db','redis','kafka'):
            try:
                cid=subprocess.check_output([*demo['COMPOSE'],'ps','-q',name],text=True,timeout=20).strip()
                if cid and cid.isalnum():
                    pids[name]=int(subprocess.check_output(['docker','inspect','--format','{{.State.Pid}}',cid],
                                                          text=True,timeout=15))
            except (subprocess.SubprocessError,ValueError):
                pass
    return pids


def proc(pid):
    stat=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
    ticks=int(stat[11])+int(stat[12])
    return [ticks,int(stat[21]),int(stat[17]),stat[0]]


def host(pids):
    row=dict(at=micros(),cpu={k:int(v) for k,v in (s.split() for s in (read('cpu.stat') or '').splitlines())},
             process={},cgroupBytes=usage()['memory_bytes'])
    try:
        # All guest vCPUs, not the application alone. Keep steal separate from cgroup throttling.
        line=Path('/proc/stat').read_text().splitlines()[0].split()
        row['cpuTicks']=dict(zip(('user','nice','system','idle','iowait','irq','softirq','steal'),map(int,line[1:9])))
    except (OSError,IndexError,ValueError):
        pass
    for name,pid in pids.items():
        try:
            row['process'][name]=proc(pid)
        except (OSError,ValueError,IndexError):
            continue
    for kind in ('cpu','io','memory'):
        values=(read(kind+'.pressure') or '').splitlines()
        if values:
            row[kind+'StallUs']=int(values[0].split('total=')[-1])
    row['sampleUs']=micros()-row['at']
    return row


class Watch:
    """Sampling continues independently of pool starvation and Prometheus timeouts."""
    def __init__(self,data):
        self.data=data
        self.stop=threading.Event()

    def __enter__(self):
        pids=process_ids()
        series=self.data['hostSamples']=[]
        self.data['procUnits']=dict(fields=['cpuTicks','rssPages','threads','state'],
                                   hz=os.sysconf('SC_CLK_TCK'),pageSize=os.sysconf('SC_PAGE_SIZE'))
        def run():
            while not self.stop.is_set():
                series.append(host(pids))
                self.stop.wait(1)
        self.thread=threading.Thread(target=run,daemon=True)
        self.thread.start()
        return self

    def __exit__(self,*args):
        self.stop.set()
        self.thread.join()


def scrape(operator,port):
    conn=HTTPConnection('127.0.0.1',port,timeout=10)
    keep=('jvm_gc_pause_seconds_count','jvm_gc_pause_seconds_sum','jvm_gc_pause_seconds_max',
          'jvm_memory_used_bytes','jvm_threads_live_threads','process_cpu_usage',
          'hikaricp_connections_pending','hikaricp_connections_acquire_seconds_count',
          'hikaricp_connections_acquire_seconds_sum','hikaricp_connections_acquire_seconds_max',
          'hikaricp_connections_timeout_total','tomcat_threads_busy_threads','tomcat_threads_current_threads',
          'tomcat_threads_config_max_threads','climb_guide_active','climb_guide_degraded_total',
          'climb_mybatis_seconds_count','climb_mybatis_seconds_sum',
          'climb_events_claim_seconds_count','climb_events_claim_seconds_sum',
          'climb_events_send_seconds_count','climb_events_send_seconds_sum')
    data=Counter()
    try:
        conn.request('GET','/actuator/prometheus',headers={'Authorization':'Bearer '+operator})
        r=conn.getresponse()
        assert r.status==200, r.status
        for line in r.read().decode().splitlines():
            name=line.split('{',1)[0].split(' ',1)[0]
            if name in keep:
                value=float(line.split()[-1])
                if name.endswith('_max'):
                    data[name]=max(data[name],value)
                else:
                    data[name]+=value
                if name=='jvm_memory_used_bytes' and 'area="heap"' in line:
                    data['heapBytes']+=value
            if name=='jvm_threads_states_threads' and 'state="' in line:
                data['threads_'+line.split('state="')[1].split('"')[0]]=float(line.split()[-1])
    finally:
        conn.close()
    return data


def sample(operator):
    row=dict(at=micros(),system=usage(),nodes=metrics(operator))
    for port in instances:
        row['nodes'][port].update(scrape(operator,port))
    with connect() as conn,conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM sale_events WHERE status<>'DONE'")
        row['backlog']=cur.fetchone()[0]
        cur.execute("""SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_row_lock_waits',
            'Innodb_row_lock_time','Innodb_row_lock_time_max','Innodb_row_lock_current_waits',
            'Threads_connected','Threads_running','Slow_queries','Innodb_deadlocks')""")
        row.update({k:int(v) for k,v in cur.fetchall()})
    with redis.Redis(host='127.0.0.1',port=18745,socket_timeout=2,socket_connect_timeout=2) as client:
        stats=client.info('stats')
        row['redis']={k:stats[k] for k in ('keyspace_hits','keyspace_misses','total_commands_processed')}
    row['endUs']=micros()
    return row
