
import json

data = json.load(open('data/meeting_results_20261129.json'))

q_box4_ret = 0.0
q_box5_ret = 0.0
fc_box4_ret = 0.0
fc_box5_ret = 0.0

for r_no, d in data.items():
    finishers = d['finishers']
    if len(finishers) < 2: continue
    p1 = finishers[0]['no']
    p2 = finishers[1]['no']
    
    t4 = d['top4_model']
    t5 = d['top5_model']
    divs = d['dividends']
    
    # find quinella
    q_val = 0.0
    fc_val = 0.0
    for k, v in divs.items():
        if k.startswith('QUINELLA_') and 'PLACE' not in k:
            q_val = float(v.replace(',', ''))
        if k.startswith('FORECAST_'):
            fc_val = float(v.replace(',', ''))
            
    if p1 in t4 and p2 in t4:
        q_box4_ret += q_val
        fc_box4_ret += fc_val
        print(f'R{r_no} Hit Top 4: Q={q_val}, FC={fc_val}')
    elif p1 in t5 and p2 in t5:
        q_box5_ret += q_val
        fc_box5_ret += fc_val
        print(f'R{r_no} Hit Top 5: Q={q_val}, FC={fc_val}')

tot_q5 = q_box4_ret + q_box5_ret
tot_fc5 = fc_box4_ret + fc_box5_ret

print('=== CARD-WIDE SUMMARY ===')
staked_q4 = 6 * 10 * 11
staked_q5 = 10 * 10 * 11
staked_fc4 = 12 * 10 * 11

print('Top-4 Quinella Box: Staked', staked_q4, 'Returned', q_box4_ret, 'Net', q_box4_ret - staked_q4, 'ROI%', (q_box4_ret - staked_q4) / staked_q4 * 100)
print('Top-5 Quinella Box: Staked', staked_q5, 'Returned', tot_q5, 'Net', tot_q5 - staked_q5, 'ROI%', (tot_q5 - staked_q5) / staked_q5 * 100)
print('Top-4 Forecast Box: Staked', staked_fc4, 'Returned', fc_box4_ret, 'Net', fc_box4_ret - staked_fc4, 'ROI%', (fc_box4_ret - staked_fc4) / staked_fc4 * 100)
