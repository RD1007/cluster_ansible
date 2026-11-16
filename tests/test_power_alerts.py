#!/usr/bin/env python3
"""Compile real power rules and test completeness guards with isolated fixtures."""
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import jinja2
import yaml

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)
    source=(ROOT/'roles/bmc_power/templates/alerts.yml.j2').read_text()
    (path/'rules.yml').write_text(jinja2.Template(source).render(
        bmc_power_expected_nodes=3,bmc_power_warning_watts=9000,bmc_power_critical_watts=9500))
    targets=['cxl05','cxl07','cxl09']
    def series(nodes):
        result=[]
        for node in nodes:
            label='{monitored_cluster="cxl",monitored_node="'+node+'"}'
            for metric, values in [('phoenix_chassis_power_watts','1500+0x10'),
                                   ('phoenix_bmc_collection_success','1+0x10'),
                                   ('phoenix_bmc_sample_timestamp_seconds','0+60x10')]:
                result.append({'series':metric+label,'values':values})
        return result
    tests={'rule_files':['rules.yml'],'evaluation_interval':'1m','tests':[
        {'interval':'1m','input_series':series(targets),
         'promql_expr_test':[{'expr':'phoenix_chassis_power_total_watts','eval_time':'4m',
                             'exp_samples':[{'labels':'{__name__="phoenix_chassis_power_total_watts"}','value':4500}]}]},
        {'interval':'1m','input_series':series(targets[:2]),
         'promql_expr_test':[{'expr':'phoenix_chassis_power_total_watts','eval_time':'4m','exp_samples':[]}]},
        {'interval':'1m','input_series':[{'series':'phoenix_bmc_expected_nodes','values':'3+0x10'}],
         'alert_rule_test':[{'eval_time':'3m','alertname':'BMCPowerMetricsMissing','exp_alerts':[
             {'exp_labels':{'severity':'warning','monitored_cluster':'cxl'},'exp_annotations':{'summary':'Chassis aggregate unavailable; do not interpret as low power'}}]}]}]}
    (path/'test.yml').write_text(yaml.safe_dump(tests))
    subprocess.run([str(Path(shutil.which(sys.argv[1]) or sys.argv[1]).resolve()),'test','rules',str(path/'test.yml')],check=True,cwd=path)
