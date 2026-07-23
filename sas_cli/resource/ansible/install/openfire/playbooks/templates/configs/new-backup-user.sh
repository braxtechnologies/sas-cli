#!/bin/bash

mysql_note "Creating 'backup_$MYSQL_USER' user..."

if [ -n "$MYSQL_USER" ] && [ -n "$MYSQL_PASSWORD" ] && [ -n "$MYSQL_DATABASE" ]; then
  docker_process_sql --database=mysql <<<"CREATE USER 'backup_$MYSQL_USER'@'%' IDENTIFIED BY '$MYSQL_PASSWORD';"
  mysql_note "Grant permissions for 'backup_$MYSQL_USER' user"
  docker_process_sql --database=mysql <<<"GRANT SELECT,SHOW VIEW,SUPER,LOCK TABLES,RELOAD,REPLICATION CLIENT ON *.* TO 'backup_$MYSQL_USER'@'%';"
  mysql_note "Flush privileges for 'backup_$MYSQL_USER' user"
  docker_process_sql --database=mysql <<<"FLUSH PRIVILEGES;"
else
  mysql_note "You do not set MYSQL_USER and MYSQL_PASSWORD for your deployment."
fi