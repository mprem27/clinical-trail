"""Replay equal-slot policies and compute sharp binary assignment bounds."""

import numpy as np
import pandas as pd


def ratio(numerator, denominator):
    return float(numerator / denominator) if denominator else None


def bounds(tp, fp, fn, tn, ua, un):
    n = tp + fp + fn + tn + ua + un
    a = tp + fp + ua
    return {
        'known_sensitivity': ratio(tp, tp + fn),
        'confirmed_precision': ratio(tp, tp + fp),
        'precision_low': ratio(tp, a),
        'precision_high': ratio(tp + ua, a),
        'sensitivity_low': ratio(tp, tp + fn + un),
        'sensitivity_high': ratio(tp + ua, tp + fn + ua),
        'false_alerts_low_per_100': ratio(100 * fp, n),
        'false_alerts_high_per_100': ratio(100 * (fp + ua), n),
    }


def cells(label, selected):
    labels = [label == 1, label == 0, np.isnan(label)]
    return np.array([int((labels[i] & mask).sum())
                     for i, mask in ((0, selected), (1, selected), (0, ~selected),
                                     (1, ~selected), (2, selected), (2, ~selected))])


def slot_selection(batch, slots, rng, threshold):
    ranks = np.argsort(-batch.score.to_numpy(), kind='stable')
    eligible = ranks[batch.score.to_numpy()[ranks] >= threshold]
    selected = {
        'arrival_order': np.arange(slots),
        'random_seeded': rng.permutation(len(batch))[:slots],
        'frozen_top_k': ranks[:slots],
        'cutoff_first_fifo_fill': np.r_[eligible[:slots], np.flatnonzero(
            ~np.isin(np.arange(len(batch)), eligible))[:max(0, slots-len(eligible))]],
    }
    if 'first_stage' in batch:
        pool = np.argsort(-batch.first_stage.to_numpy(), kind='stable')[:2*slots]
        selected['two_stage_frozen'] = ranks[np.isin(ranks, pool)][:slots]
    for key, picks in selected.items():
        mask = np.zeros(len(batch), dtype=bool)
        mask[picks] = True
        assert int(mask.sum()) == slots
        yield key, mask


def summarize(frame, budget, batch_size=100, seed=198, threshold=.47):
    if budget not in range(101) or batch_size < 1:
        raise ValueError('The review budget is an integer from 0 to 100 and the batch size must be positive.')
    if frame.nct_id.duplicated().any() or not frame.score.between(0,1).all():
        raise ValueError('One bounded score per trial is required.')
    data = frame.sort_values(['start_date','nct_id']).reset_index(drop=True)
    rng = np.random.default_rng(seed)
    samples = {}
    for i in range(0, len(data), batch_size):
        batch = data.iloc[i:i+batch_size]
        capacity = len(batch)*budget//100
        label = batch.label.to_numpy(dtype=float)
        competing = batch.competing.to_numpy(dtype=bool) & np.isnan(label)
        for name, selected in slot_selection(batch, capacity, rng, threshold):
            samples.setdefault(name, []).append((cells(label, selected),
                                                  cells(label[~competing], selected[~competing]),
                                                  int((competing & selected).sum()), int(competing.sum())))
    results = []
    for name, blocks in samples.items():
        stats = np.array([x[0] for x in blocks])
        totals = stats.sum(axis=0)
        tp, fp, fn, tn, ua, un = totals
        n, a = int(totals.sum()), int(tp+fp+ua)
        indices = np.random.default_rng(seed+71).integers(0,len(stats),size=(1200,len(stats)))
        draws = stats[indices].sum(axis=1)
        intervals = {}
        for label, denom in [('known_sensitivity', draws[:,0]+draws[:,2]),
                             ('confirmed_precision', draws[:,0]+draws[:,1])]:
            valid = denom > 0
            ci = np.quantile(draws[valid,0]/denom[valid],[.025,.975]) if valid.any() else [None,None]
            intervals.update({f'{label}_ci_low':ci[0], f'{label}_ci_high':ci[1]})
        noncomp = np.array([x[1] for x in blocks]).sum(axis=0)
        comp_alerts, comp_all = sum(x[2] for x in blocks), sum(x[3] for x in blocks)
        results.append({'policy':name,'budget_per_100':budget,'batch_count':len(blocks),
                        'screened':n,'reviewed':a,'unspent_full_slots':0,
                        'fractional_slot_rounding_loss':n*budget/100-a,
                        'tp':int(tp),'fp':int(fp),'fn':int(fn),'tn':int(tn),
                        'unresolved_selected':int(ua),'unresolved_not_selected':int(un),
                        'unresolved_competing_selected':comp_alerts,'unresolved_competing_total':comp_all,
                        **bounds(*totals),**intervals,
                        **{f'noncompeting_{k}':v for k,v in bounds(*noncomp).items()}})
    return results
