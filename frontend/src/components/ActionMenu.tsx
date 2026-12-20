import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { ChevronDownIcon, GearIcon } from './Icons';

export interface ActionMenuItem {
  id: string;
  label: string;
  icon?: ReactNode;
  onSelect?: () => void;
  to?: string;
  disabled?: boolean;
  danger?: boolean;
  title?: string;
  ariaLabel?: string;
  dividerBefore?: boolean;
  data?: Record<string, string | undefined>;
}

interface ActionMenuProps {
  items: ActionMenuItem[];
  label?: string;
  ariaLabel: string;
  menuAriaLabel?: string;
  triggerData?: Record<string, string | undefined>;
  /**
   * `labeled` shows the label and a chevron (page headers, panels).
   * `icon` shows only a gear, for table rows where the column header already
   * names the actions; the accessible name still comes from `ariaLabel`.
   */
  variant?: 'labeled' | 'icon';
}

function enabledItems(menu: HTMLElement | null): HTMLElement[] {
  if (!menu) {
    return [];
  }
  return Array.from(
    menu.querySelectorAll<HTMLElement>(
      '[role="menuitem"]:not([disabled]):not([aria-disabled="true"])',
    ),
  );
}

export function ActionMenu({
  items,
  label = 'Azioni',
  ariaLabel,
  menuAriaLabel,
  triggerData,
  variant = 'labeled',
}: ActionMenuProps) {
  const iconOnly = variant === 'icon';
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<CSSProperties>({});
  const triggerId = useId();
  const menuId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const initialFocusRef = useRef<'first' | 'last'>('first');

  const closeMenu = useCallback((returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) {
      triggerRef.current?.focus();
    }
  }, []);

  const focusItem = useCallback((index: number, itemsList?: HTMLElement[]) => {
    const list = itemsList ?? enabledItems(menuRef.current);
    if (list.length === 0) {
      return;
    }
    const normalized = ((index % list.length) + list.length) % list.length;
    list[normalized]?.focus();
  }, []);

  const updatePosition = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) {
      return;
    }
    const rect = trigger.getBoundingClientRect();
    const menuWidth = 236;
    const viewportWidth = window.innerWidth || 1024;
    const viewportHeight = window.innerHeight || 768;
    const right = Math.max(8, viewportWidth - rect.right);
    let top = rect.bottom + 4;
    const menu = menuRef.current;
    if (menu) {
      const menuRect = menu.getBoundingClientRect();
      if (
        menuRect.height > 0 &&
        rect.bottom + 4 + menuRect.height > viewportHeight - 8 &&
        rect.top - 4 - menuRect.height >= 8
      ) {
        top = rect.top - menuRect.height - 4;
      }
    }
    const left = Math.max(
      8,
      Math.min(rect.left, viewportWidth - menuWidth - 8),
    );
    setPosition({
      top: Math.max(8, top),
      left: right >= viewportWidth - 8 ? left : undefined,
      right: right < viewportWidth - 8 ? right : undefined,
    });
  }, []);

  useLayoutEffect(() => {
    if (!open) {
      return;
    }
    updatePosition();
    const list = enabledItems(menuRef.current);
    focusItem(initialFocusRef.current === 'last' ? -1 : 0, list);
  }, [focusItem, open, updatePosition]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onPointerDown = (event: PointerEvent | MouseEvent) => {
      const target = event.target as Node | null;
      if (
        target &&
        (triggerRef.current?.contains(target) || menuRef.current?.contains(target))
      ) {
        return;
      }
      setOpen(false);
    };
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        closeMenu(true);
      }
    };
    const onResize = () => setOpen(false);
    // The popover is position: fixed; keep it attached to the trigger when the
    // page or a scrollable table moves underneath it.
    const onScroll = (event: Event) => {
      if (menuRef.current && event.target instanceof Node && menuRef.current.contains(event.target)) {
        return;
      }
      updatePosition();
    };
    document.addEventListener('pointerdown', onPointerDown, true);
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown, true);
    window.addEventListener('resize', onResize);
    window.addEventListener('scroll', onScroll, true);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown, true);
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown, true);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [closeMenu, open, updatePosition]);

  function handleTriggerKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) {
        initialFocusRef.current = event.key === 'ArrowUp' ? 'last' : 'first';
        setOpen(true);
      } else {
        focusItem(event.key === 'ArrowDown' ? 0 : -1);
      }
    }
  }

  function handleMenuKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const list = enabledItems(menuRef.current);
    if (list.length === 0) {
      return;
    }
    const currentIndex = list.indexOf(document.activeElement as HTMLElement);
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      focusItem(currentIndex + 1, list);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      focusItem(currentIndex - 1, list);
    } else if (event.key === 'Home') {
      event.preventDefault();
      focusItem(0, list);
    } else if (event.key === 'End') {
      event.preventDefault();
      focusItem(-1, list);
    } else if (event.key === 'Tab') {
      setOpen(false);
    }
  }

  function sharedItemProps(item: ActionMenuItem) {
    return {
      role: 'menuitem' as const,
      className: `action-menu-item${item.danger ? ' is-danger' : ''}`,
      'aria-label': item.ariaLabel ?? undefined,
      'aria-disabled': item.disabled ? true : undefined,
      title: item.title,
      'data-action-id': item.id,
      ...item.data,
    };
  }

  return (
    <div className="action-menu">
      <button
        type="button"
        id={triggerId}
        ref={triggerRef}
        className={`secondary action-menu-trigger${iconOnly ? ' is-icon' : ''}${
          open ? ' is-open' : ''
        }`}
        title={iconOnly ? label : undefined}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={ariaLabel}
        {...triggerData}
        onClick={() => {
          initialFocusRef.current = 'first';
          setOpen((value) => !value);
        }}
        onKeyDown={handleTriggerKeyDown}
      >
        {iconOnly ? (
          <GearIcon className="action-menu-gear" />
        ) : (
          <>
            <span>{label}</span>
            <ChevronDownIcon className="action-menu-chevron" />
          </>
        )}
      </button>
      {open &&
        createPortal(
          <div
            ref={menuRef}
            id={menuId}
            className="action-menu-popover"
            role="menu"
            aria-labelledby={menuAriaLabel ? undefined : triggerId}
            aria-label={menuAriaLabel}
            style={position}
            onKeyDown={handleMenuKeyDown}
          >
            {items.map((item) => {
              const common = sharedItemProps(item);
              return (
                <div key={item.id} className="action-menu-entry">
                  {item.dividerBefore && (
                    <div className="action-menu-separator" role="separator" />
                  )}
                  {item.to && !item.disabled ? (
                    <Link
                      {...common}
                      to={item.to}
                      onClick={() => closeMenu(false)}
                    >
                      {item.icon && (
                        <span className="action-menu-icon" aria-hidden="true">
                          {item.icon}
                        </span>
                      )}
                      <span className="action-menu-label">{item.label}</span>
                    </Link>
                  ) : (
                    <button
                      {...common}
                      type="button"
                      disabled={item.disabled}
                      onClick={() => {
                        if (item.disabled) {
                          return;
                        }
                        closeMenu(false);
                        item.onSelect?.();
                      }}
                    >
                      {item.icon && (
                        <span className="action-menu-icon" aria-hidden="true">
                          {item.icon}
                        </span>
                      )}
                      <span className="action-menu-label">{item.label}</span>
                    </button>
                  )}
                </div>
              );
            })}
          </div>,
          document.body,
        )}
    </div>
  );
}
