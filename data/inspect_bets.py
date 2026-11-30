import json

preds = json.load(open('data/frozen_predictions_20261129.json'))
results = json.load(open('data/meeting_results_20261129.json'))

for r_no in range(1, 12):
    r_key = f"Sha Tin_R{r_no}"
    runners = preds[r_key]
    res = results[str(r_no)]
    finishers = res['finishers']
    divs = res['dividends']
    
    print(f"=== RACE {r_no} ===")
    by_rank = sorted(runners, key=lambda x: x.get('gs_rank', 999))
    top1 = by_rank[0]
    
    # Check horses with win_stake_active or is_primary
    bets = [x for x in runners if x.get('win_stake_active') or x.get('is_primary')]
    for b in bets:
        f_pos = "Unplaced (>4th)"
        for f in finishers:
            if f['no'] == b['no']:
                if f['place'] == 1:
                    win_div = divs.get(f"WIN_{b['no']}", "N/A")
                    f_pos = f"WON (1st) paying ${win_div}"
                else:
                    f_pos = f"Finished {f['place']}th"
        
        status = "PASSED / NO CASH BET (Exotic Key Only)" if b.get('win_stake_active') == 0 else "ACTIVE CASH BET (Win + Place)"
        print(f"  Horse: #{b['no']} {b['name']} (Odds: {b.get('win_odds')})")
        print(f"  Play Type: {status}")
        print(f"  Model Note: {b.get('primary_reason')}")
        print(f"  Actual Finish: {f_pos}")
        print()
