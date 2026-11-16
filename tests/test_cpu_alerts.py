#!/usr/bin/env python3
"""Offline CPU sensor filtering and hardware-aware warning/critical checks."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import yaml

ROOT=Path(__file__).resolve().parents[1]
base={'cluster':'cxl','node':'cxl05','job':'cxl-hosts-cpu','instance':'10.0.0.5:9100','chip':'cpu0','sensor':'temp1'}
def series(temp,label='Tctl',critical=None,labels=base):
    render=lambda d:'{'+','.join(k+'="'+v+'"' for k,v in d.items())+'}'
    values=[{'series':'node_hwmon_temp_celsius'+render(labels),'values':f'{temp}+0x10'},
            {'series':'node_hwmon_sensor_label'+render(dict(labels,label=label)),'values':'1+0x10'}]
    if critical is not None:
        values.append({'series':'node_hwmon_temp_crit_celsius'+render(labels),'values':f'{critical}+0x10'})
    return values
with tempfile.TemporaryDirectory() as temporary:
    directory=Path(temporary)
    (directory/'rules.yml').write_text((ROOT/'monitoring/prometheus/phoenix-cpu-alerts.yml').read_text())
    tests={'rule_files':['rules.yml'],'evaluation_interval':'1m','tests':[
        {'interval':'1m','input_series':series(90),'alert_rule_test':[
            {'eval_time':'2m','alertname':'CPUTemperatureWarning','exp_alerts':[]},
            {'eval_time':'4m','alertname':'CPUTemperatureWarning','exp_alerts':[
                {'exp_labels':dict(base,label='Tctl',severity='warning'),
                 'exp_annotations':{'summary':'CPU temperature above warning threshold on cxl05',
                                   'description':'Hardware critical minus 10 C where available; otherwise provisional 85 C. EPYC readings are Tctl.'}}]}]},
        {'interval':'1m','input_series':series(90,'Package id 0',105),
         'alert_rule_test':[{'eval_time':'4m','alertname':'CPUTemperatureWarning','exp_alerts':[]}]},
        {'interval':'1m','input_series':series(106,'Package id 0',105),
         'alert_rule_test':[{'eval_time':'2m','alertname':'CPUTemperatureCritical','exp_alerts':[
             {'exp_labels':dict(base,label='Package id 0',severity='critical'),
              'exp_annotations':{'summary':'CPU reached its reported hardware critical threshold on cxl05'}}]}]},
        {'interval':'1m','input_series':series(100,'Composite'),
         'promql_expr_test':[{'expr':'phoenix_cpu_temperature_celsius','eval_time':'4m','exp_samples':[]}]},
        {'interval':'1m','input_series':[{'series':'up{job="cxl-hosts-cpu",cluster="cxl",node="cxl05",instance="10.0.0.5:9100"}',
                                        'values':'1+0x10'}],
         'alert_rule_test':[{'eval_time':'4m','alertname':'CPUTemperatureSensorsMissing','exp_alerts':[
             {'exp_labels':{k:v for k,v in dict(base,severity='warning').items() if k not in ('chip','sensor')},
              'exp_annotations':{'summary':'Expected two CPU package/control sensors on cxl05'}}]}]}]}
    fixture=directory/'test.yml';fixture.write_text(yaml.safe_dump(tests))
    subprocess.run([str(Path(shutil.which(sys.argv[1]) or sys.argv[1]).resolve()),'test','rules',str(fixture)],cwd=directory,check=True)
