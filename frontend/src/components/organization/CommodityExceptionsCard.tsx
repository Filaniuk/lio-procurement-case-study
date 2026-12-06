'use client';

import { useEffect, useState } from 'react';
import type * as api from '@/lib/api';
import { useCommodityGroups } from '@/lib/hooks/useCommodityGroups';
import { Button, Input } from '@/components/base';

interface Props {
  rules: api.CommodityRule[];
  saving: boolean;
  onSave: (settings: Partial<api.OrganizationSettings>) => void;
  onError: (message: string) => void;
}

interface RuleDraft {
  items: string;
  synonyms: string;
  commodityGroupId: string;
  minUnitPrice: string;
  maxUnitPrice: string;
}

const EMPTY_RULE: RuleDraft = {
  items: '',
  synonyms: '',
  commodityGroupId: '',
  minUnitPrice: '',
  maxUnitPrice: '',
};

const toText = (value: number | null) => (value === null ? '' : String(value));
const toNumber = (text: string) => (text.trim() ? Number(text) : null);

const toDraft = (rule: api.CommodityRule): RuleDraft => ({
  items: rule.items,
  synonyms: rule.synonyms.join(', '),
  commodityGroupId: String(rule.commodity_group_id),
  minUnitPrice: toText(rule.min_unit_price),
  maxUnitPrice: toText(rule.max_unit_price),
});

const toRule = (draft: RuleDraft): api.CommodityRule => ({
  items: draft.items.trim(),
  synonyms: draft.synonyms.split(',').map((s) => s.trim()).filter(Boolean),
  commodity_group_id: Number(draft.commodityGroupId),
  min_unit_price: toNumber(draft.minUnitPrice),
  max_unit_price: toNumber(draft.maxUnitPrice),
});

const hasInvalidRange = (draft: RuleDraft) => {
  const min = toNumber(draft.minUnitPrice);
  const max = toNumber(draft.maxUnitPrice);
  return (
    (min !== null && !(min >= 0)) ||
    (max !== null && !(max > 0)) ||
    (min !== null && max !== null && min >= max)
  );
};

export function CommodityExceptionsCard({ rules, saving, onSave, onError }: Props) {
  const { data: commodityGroups } = useCommodityGroups();
  const [drafts, setDrafts] = useState<RuleDraft[]>([]);

  useEffect(() => {
    setDrafts(rules.map(toDraft));
  }, [rules]);

  const update = (index: number, field: keyof RuleDraft, value: string) => {
    setDrafts(drafts.map((draft, i) => (i === index ? { ...draft, [field]: value } : draft)));
  };

  const save = () => {
    if (drafts.some((draft) => !draft.items.trim() || !draft.commodityGroupId)) {
      onError('Every exception needs items and a commodity group');
      return;
    }
    if (drafts.some(hasInvalidRange)) {
      onError('Unit prices must be positive, with the min below the max, or empty for no limit');
      return;
    }
    onSave({ commodity_rules: drafts.map(toRule) });
  };

  return (
    <div className="lio-card p-6">
      <h2 className="text-xl font-semibold tracking-tight text-ink">Commodity Exceptions</h2>
      <p className="text-sm text-ink/55 mt-1 mb-4">
        Requests for these items are booked under the chosen commodity group. A unit price range
        (above the min, up to the max) lets the same items go to different groups, e.g. standard and
        premium. Ranges for the same items may not overlap.
      </p>

      <div className="space-y-4">
        {drafts.length === 0 && (
          <p className="text-sm text-ink/50">No exceptions. Commodity groups come from the AI classification.</p>
        )}
        {drafts.map((draft, index) => (
          <div key={index} className="rounded-xl border border-line p-4 space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <Input
                label="Items"
                value={draft.items}
                onChange={(e) => update(index, 'items', e.target.value)}
                placeholder="e.g. cable ties"
                disabled={saving}
              />
              <div>
                <label className="block text-sm font-medium text-ink/70 mb-1.5">Commodity group</label>
                <select
                  value={draft.commodityGroupId}
                  onChange={(e) => update(index, 'commodityGroupId', e.target.value)}
                  disabled={saving}
                  className="h-11 w-full px-3.5 border border-line rounded-xl text-sm text-ink bg-white focus:outline-none focus:ring-2 focus:ring-accent-deep/60"
                >
                  <option value="">{commodityGroups ? 'Select a commodity group' : 'Loading...'}</option>
                  {commodityGroups?.map((group) => (
                    <option key={group.id} value={group.id}>
                      {group.id} - {group.category} - {group.name}
                    </option>
                  ))}
                </select>
              </div>
              <Input
                label="Synonyms (comma separated)"
                value={draft.synonyms}
                onChange={(e) => update(index, 'synonyms', e.target.value)}
                placeholder="e.g. zip tie, tie wrap"
                disabled={saving}
              />
              <div className="grid grid-cols-2 gap-3">
                <Input
                  label="Min unit price ($)"
                  type="number"
                  min="0"
                  step="0.01"
                  value={draft.minUnitPrice}
                  onChange={(e) => update(index, 'minUnitPrice', e.target.value)}
                  placeholder="No minimum"
                  disabled={saving}
                />
                <Input
                  label="Max unit price ($)"
                  type="number"
                  min="0"
                  step="0.01"
                  value={draft.maxUnitPrice}
                  onChange={(e) => update(index, 'maxUnitPrice', e.target.value)}
                  placeholder="No maximum"
                  disabled={saving}
                />
              </div>
            </div>
            <div className="text-right">
              <button
                type="button"
                onClick={() => setDrafts(drafts.filter((_, i) => i !== index))}
                disabled={saving}
                className="text-red-600 hover:text-red-700 text-sm"
              >
                Remove
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="flex items-center justify-between mt-4">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setDrafts([...drafts, EMPTY_RULE])}
          disabled={saving}
        >
          + Add exception
        </Button>
        <Button type="button" onClick={save} loading={saving} disabled={saving}>
          Save exceptions
        </Button>
      </div>
    </div>
  );
}
