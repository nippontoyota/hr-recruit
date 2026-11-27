import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import * as PopoverPrimitive from '@radix-ui/react-popover';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Check, ChevronDown, Search, SlidersHorizontal, X } from 'lucide-react';
import { cn } from '../../lib/utils';
import type { PipelineStage } from '../../types';

export interface StageFilterOption {
  value: string;
  label: string;
  stages: PipelineStage[];
  dotClass: string;
  chipClass: string;
  activeClass: string;
}

interface CandidateFiltersProps {
  searchQuery: string;
  onSearchChange: (value: string) => void;
  selectedStageValue: string;
  onStageSelect: (option: StageFilterOption | null) => void;
  stageOptions: StageFilterOption[];
  searchPlaceholder?: string;
  leadingActions?: ReactNode;
  action?: ReactNode;
}

export function CandidateFilters({
  searchQuery,
  onSearchChange,
  selectedStageValue,
  onStageSelect,
  stageOptions,
  searchPlaceholder = 'Search name, ID, phone, position...',
  leadingActions,
  action,
}: CandidateFiltersProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const mirrorRef = useRef<HTMLSpanElement>(null);
  const reduceMotion = useReducedMotion();
  const [isFocused, setIsFocused] = useState(false);
  const [isComposing, setIsComposing] = useState(false);
  const [stageMenuOpen, setStageMenuOpen] = useState(false);
  const [selection, setSelection] = useState({ start: 0, end: 0, pulse: 0 });
  const [caretLeft, setCaretLeft] = useState<number | null>(null);

  const syncSelection = useCallback(() => {
    const input = inputRef.current;
    if (!input) return;
    const start = input.selectionStart ?? input.value.length;
    const end = input.selectionEnd ?? start;
    setSelection((prev) => ({ start, end, pulse: prev.pulse + 1 }));
  }, []);

  const isCollapsed = selection.start === selection.end;
  const showCustomCaret = isFocused && isCollapsed && !isComposing;

  useLayoutEffect(() => {
    const input = inputRef.current;
    const mirror = mirrorRef.current;
    if (!input || !mirror || !showCustomCaret) return;

    const caretIndex = Math.min(input.selectionStart ?? selection.start, searchQuery.length);
    mirror.textContent = searchQuery.slice(0, caretIndex);

    const styles = window.getComputedStyle(input);
    const padLeft = parseFloat(styles.paddingLeft) || 36;
    const padRight = parseFloat(styles.paddingRight) || 32;
    const textWidth = mirror.getBoundingClientRect().width;
    const rawLeft = padLeft + textWidth - input.scrollLeft;
    const maxLeft = Math.max(padLeft, input.clientWidth - padRight);
    const clamped = Math.min(Math.max(rawLeft, padLeft - 1), maxLeft);

    setCaretLeft(clamped);
  }, [searchQuery, selection, showCustomCaret]);

  const activeOption = stageOptions.find((opt) => opt.value === selectedStageValue) ?? null;

  return (
    <div
      className={cn(
        'flex flex-col items-stretch justify-center gap-2.5 px-1 pt-1',
        leadingActions ? 'xl:flex-row xl:items-center' : 'sm:flex-row sm:items-center'
      )}
    >
      {leadingActions && (
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {leadingActions}
        </div>
      )}
      <div className="group flex w-full min-w-0 flex-1 max-w-xl flex-col gap-1 rounded-xl border border-red-300/80 bg-white p-1 shadow-xs transition-colors duration-200 hover:border-red-400 focus-within:border-red-500 sm:flex-row sm:items-center sm:gap-1">
        <div className="relative flex min-w-0 flex-1 items-center overflow-hidden">
          <label htmlFor="candidate-search" className="sr-only">
            Search candidates
          </label>
          <Search
            className="pointer-events-none absolute left-3 h-4 w-4 text-red-400 transition-colors group-focus-within:text-red-600"
            aria-hidden="true"
          />
          <span
            ref={mirrorRef}
            aria-hidden="true"
            className="pointer-events-none invisible absolute left-0 top-0 whitespace-pre font-sans text-base font-semibold tracking-normal"
          />
          <input
            ref={inputRef}
            id="candidate-search"
            type="text"
            inputMode="search"
            value={searchQuery}
            onChange={(event) => {
              const target = event.currentTarget;
              onSearchChange(target.value);
              const start = target.selectionStart ?? target.value.length;
              const end = target.selectionEnd ?? start;
              setSelection((prev) => ({ start, end, pulse: prev.pulse + 1 }));
            }}
            onFocus={() => {
              setIsFocused(true);
              syncSelection();
            }}
            onBlur={() => setIsFocused(false)}
            onSelect={syncSelection}
            onKeyUp={syncSelection}
            onMouseUp={syncSelection}
            onScroll={syncSelection}
            onCompositionStart={() => setIsComposing(true)}
            onCompositionEnd={() => {
              setIsComposing(false);
              syncSelection();
            }}
            placeholder={searchPlaceholder}
            aria-describedby="candidate-search-help"
            className={cn(
              'h-8 w-full rounded-lg bg-transparent pl-9 pr-8 font-sans text-base font-semibold tracking-normal text-slate-900 placeholder:font-medium placeholder:text-base placeholder:text-slate-400 focus:outline-none focus-visible:outline-none',
              showCustomCaret ? 'caret-transparent' : 'caret-red-600'
            )}
          />
          {showCustomCaret && caretLeft !== null && (
            <span
              key={selection.pulse}
              aria-hidden="true"
              style={{ left: `${caretLeft}px` }}
              className="pointer-events-none absolute top-1/2 h-[19px] w-[2.5px] -translate-y-1/2 rounded-full bg-red-600 animate-search-caret motion-reduce:animate-none"
            />
          )}
          <span id="candidate-search-help" className="sr-only">
            {searchPlaceholder}
          </span>
          {searchQuery && (
            <button
              type="button"
              aria-label="Clear candidate search"
              onClick={() => {
                onSearchChange('');
                inputRef.current?.focus();
              }}
              className="absolute right-2 rounded-full p-1 text-slate-400 transition-colors hover:bg-red-50 hover:text-red-600 focus:outline-none cursor-pointer"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>

        <div className="hidden h-5 w-px shrink-0 bg-red-100 sm:block mx-0.5" aria-hidden="true" />

        <div className="relative w-full shrink-0 sm:w-44">
          <PopoverPrimitive.Root open={stageMenuOpen} onOpenChange={setStageMenuOpen}>
            <PopoverPrimitive.Trigger asChild>
              <motion.button
                id="candidate-stage-filter"
                type="button"
                whileTap={reduceMotion ? undefined : { scale: 0.97 }}
                aria-label="Filter by pipeline stage"
                aria-expanded={stageMenuOpen}
                aria-haspopup="dialog"
                className={cn(
                  'flex h-8 w-full items-center justify-between gap-2 rounded-lg border px-2.5 text-xs sm:text-sm font-medium transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-red-400/40',
                  activeOption
                    ? activeOption.activeClass
                    : 'border-red-200/70 bg-red-50/80 text-red-700 hover:bg-red-100/70'
                )}
              >
                <span className="flex min-w-0 items-center gap-2">
                  {activeOption ? (
                    <span className={cn('h-2.5 w-2.5 shrink-0 rounded-full', activeOption.dotClass)} aria-hidden="true" />
                  ) : (
                    <SlidersHorizontal className="h-3.5 w-3.5 shrink-0 text-red-500" aria-hidden="true" />
                  )}
                  <span className="truncate font-semibold">
                    {activeOption ? activeOption.label : 'All stages'}
                  </span>
                </span>
                <motion.span
                  animate={{ rotate: stageMenuOpen ? 180 : 0 }}
                  transition={
                    reduceMotion
                      ? { duration: 0.01 }
                      : { type: 'spring', stiffness: 520, damping: 22 }
                  }
                  className="inline-flex shrink-0"
                  aria-hidden="true"
                >
                  <ChevronDown className="h-4 w-4 opacity-70" />
                </motion.span>
              </motion.button>
            </PopoverPrimitive.Trigger>
            <AnimatePresence>
              {stageMenuOpen && (
                <PopoverPrimitive.Portal forceMount>
                  <PopoverPrimitive.Content forceMount asChild align="end" sideOffset={8} collisionPadding={8}>
                    <motion.div
                      initial={reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.86, y: -10 }}
                      animate={{ opacity: 1, scale: 1, y: 0 }}
                      exit={reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.88, y: -8 }}
                      transition={
                        reduceMotion
                          ? { duration: 0.08 }
                          : { type: 'spring', stiffness: 460, damping: 20, mass: 0.75 }
                      }
                      style={{
                        transformOrigin: 'var(--radix-popover-content-transform-origin, top right)',
                      }}
                      className={cn(
                        'z-[var(--z-popover)] w-[312px] rounded-2xl border border-slate-200 bg-white p-2.5 shadow-lg outline-none overscroll-contain',
                        !stageMenuOpen && 'pointer-events-none'
                      )}
                    >
                      <div className="mb-2 flex items-center justify-between border-b border-slate-100 px-1 pb-2">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                          Stage filter
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            onStageSelect(null);
                            setStageMenuOpen(false);
                          }}
                          className={cn(
                            'rounded-md px-2 py-0.5 text-xs font-semibold transition-colors cursor-pointer',
                            activeOption
                              ? 'text-red-600 hover:bg-red-50'
                              : 'bg-slate-100 text-slate-700'
                          )}
                        >
                          All stages
                        </button>
                      </div>
                      <div className="grid grid-cols-2 gap-1.5" role="group" aria-label="Pipeline stage options">
                        {stageOptions.map((option, index) => {
                          const isSelected = activeOption?.value === option.value;
                          return (
                            <motion.button
                              key={option.value}
                              type="button"
                              aria-pressed={isSelected}
                              initial={reduceMotion ? false : { opacity: 0, y: 6, scale: 0.94 }}
                              animate={{ opacity: 1, y: 0, scale: 1 }}
                              whileHover={reduceMotion ? undefined : { scale: 1.025 }}
                              whileTap={reduceMotion ? undefined : { scale: 0.96 }}
                              transition={
                                reduceMotion
                                  ? { duration: 0.01 }
                                  : {
                                      type: 'spring',
                                      stiffness: 500,
                                      damping: 22,
                                      delay: index * 0.02,
                                    }
                              }
                              onClick={() => {
                                onStageSelect(isSelected ? null : option);
                                setStageMenuOpen(false);
                              }}
                              className={cn(
                                'flex items-center justify-between gap-1.5 rounded-xl border px-2.5 py-2 text-left text-xs font-semibold transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/30',
                                isSelected ? option.activeClass : option.chipClass
                              )}
                            >
                              <span className="flex min-w-0 items-center gap-2">
                                <span className={cn('h-2.5 w-2.5 shrink-0 rounded-full', option.dotClass)} aria-hidden="true" />
                                <span className="truncate">{option.label}</span>
                              </span>
                              {isSelected && <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
                            </motion.button>
                          );
                        })}
                      </div>
                    </motion.div>
                  </PopoverPrimitive.Content>
                </PopoverPrimitive.Portal>
              )}
            </AnimatePresence>
          </PopoverPrimitive.Root>
        </div>
      </div>
      {action}
    </div>
  );
}
