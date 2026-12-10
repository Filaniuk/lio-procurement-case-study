'use client';

import { useEffect, useState } from 'react';
import type * as api from '@/lib/api';
import { Button, Input } from '@/components/base';

interface Props {
  limit: number | null;
  saving: boolean;
  onSave: (settings: Partial<api.OrganizationSettings>) => void;
  onError: (message: string) => void;
}

export function ApprovalLimitCard({ limit, saving, onSave, onError }: Props) {
  const [draft, setDraft] = useState('');

  useEffect(() => {
    setDraft(limit === null ? '' : String(limit));
  }, [limit]);

  const save = () => {
    const value = draft.trim() ? Number(draft) : null;
    if (value !== null && !(value > 0)) {
      onError('The approval limit must be a positive amount, or empty to turn it off');
      return;
    }
    onSave({ auto_approval_limit: value });
  };

  return (
    <div className="lio-card p-6">
      <h2 className="text-xl font-semibold tracking-tight text-ink">Automatic Approval</h2>
      <p className="text-sm text-ink/55 mt-1 mb-4">
        Requests with a total under this amount are approved without a buyer. Leave empty to
        require approval for every request.
      </p>
      <div className="flex flex-col sm:flex-row gap-3 sm:items-end">
        <Input
          label="Approval limit ($)"
          type="number"
          min="0"
          step="0.01"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="No automatic approval"
          disabled={saving}
        />
        <Button type="button" onClick={save} loading={saving} disabled={saving}>
          Save
        </Button>
      </div>
    </div>
  );
}
