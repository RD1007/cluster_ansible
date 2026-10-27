# slurm_dbd

Head-only MariaDB and Ubuntu slurmdbd/slurm-wlm-mysql-plugin installation.
ansible.mysql manages the database and password through the local root
UNIX socket using python3-pymysql. Configuration uses Ubuntu's
/etc/mysql/mariadb.conf.d directory and /etc/slurm/slurmdbd.conf.
