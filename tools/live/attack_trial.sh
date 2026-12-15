#!/bin/bash
# usage: attack_trial.sh OLD_PID CASE NAME   -> loads the autosave, carries weapon-effect CASE on accessory 19 (always), P1 Attack vs P2 Defend; shots/NAME_{before,after}.png, flags diff
cd "$(dirname "$0")"
OLD=$1; CASE=$2; NAME=$3
P=$(python load_autosave.py --kill "$OLD" 2>&1 | tail -1)
python cross_table.py $P attack-accessory 19 $CASE | tail -1
python item_poke.py $P accessory 19 0x139 101 | tail -1
python pvp_round.py $P next | tail -1
python drive.py shot shots/${NAME}_before.png --scale 0.4
python pvp_round.py $P flags > shots/${NAME}_fb.txt
python pvp_round.py $P act q q --frames 3 --dir shots/t_$NAME > /dev/null 2>&1
sleep 22
python drive.py shot shots/${NAME}_after.png --scale 0.4
python pvp_round.py $P flags > shots/${NAME}_fa.txt
diff shots/${NAME}_fb.txt shots/${NAME}_fa.txt
echo PID $P
