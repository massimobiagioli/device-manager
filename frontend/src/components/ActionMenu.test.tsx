import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ActionMenu } from './ActionMenu';

describe('ActionMenu', () => {
  it('opens an accessible menu, navigates with keyboard, escapes and returns focus', async () => {
    const user = userEvent.setup();
    const onEdit = vi.fn();
    const onDelete = vi.fn();
    render(
      <ActionMenu
        ariaLabel="Azioni elemento"
        items={[
          { id: 'edit', label: 'Modifica', onSelect: onEdit },
          { id: 'disabled', label: 'Non disponibile', disabled: true, onSelect: vi.fn() },
          { id: 'delete', label: 'Elimina', danger: true, dividerBefore: true, onSelect: onDelete },
        ]}
      />,
    );
    const trigger = screen.getByRole('button', { name: 'Azioni elemento' });
    expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    await user.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    const menu = screen.getByRole('menu');
    expect(trigger).toHaveAttribute('aria-controls', menu.id);
    expect(screen.getAllByRole('menuitem')).toHaveLength(3);
    expect(screen.getByRole('menuitem', { name: 'Modifica' })).toHaveFocus();
    expect(screen.getByRole('menuitem', { name: 'Non disponibile' })).toBeDisabled();
    expect(screen.getByRole('separator')).toBeInTheDocument();

    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Elimina' })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: 'Modifica' })).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(onEdit).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();

    trigger.focus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('menu')).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole('menuitem', { name: 'Elimina' })).toHaveFocus(),
    );
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('closes on outside click and closes one menu before opening another', async () => {
    const user = userEvent.setup();
    const firstAction = vi.fn();
    const secondAction = vi.fn();
    render(
      <div>
        <ActionMenu
          ariaLabel="Azioni prima riga"
          items={[{ id: 'one', label: 'Azione uno', onSelect: firstAction }]}
        />
        <ActionMenu
          ariaLabel="Azioni seconda riga"
          items={[{ id: 'two', label: 'Azione due', onSelect: secondAction }]}
        />
      </div>,
    );
    const firstTrigger = screen.getByRole('button', { name: 'Azioni prima riga' });
    const secondTrigger = screen.getByRole('button', { name: 'Azioni seconda riga' });
    await user.click(firstTrigger);
    expect(screen.getAllByRole('menu')).toHaveLength(1);
    await user.click(secondTrigger);
    expect(screen.getAllByRole('menu')).toHaveLength(1);
    expect(firstTrigger).toHaveAttribute('aria-expanded', 'false');
    expect(secondTrigger).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('menuitem', { name: 'Azione due' })).toBeInTheDocument();

    await user.click(screen.getByRole('menuitem', { name: 'Azione due' }));
    expect(secondAction).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();

    fireEvent.pointerDown(firstTrigger);
    await user.click(firstTrigger);
    expect(screen.getByRole('menu')).toBeInTheDocument();
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });
});
