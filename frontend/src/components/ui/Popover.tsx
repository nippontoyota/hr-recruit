import * as React from "react"
import * as PopoverPrimitive from "@radix-ui/react-popover"
import { cn } from "../../lib/utils"

const Popover = PopoverPrimitive.Root

const PopoverTrigger = PopoverPrimitive.Trigger

const PopoverContent = React.forwardRef<
  React.ElementRef<typeof PopoverPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof PopoverPrimitive.Content>
>(({ className, align = "center", sideOffset = 4, ...props }, ref) => {
  const cleanupRef = React.useRef<(() => void) | null>(null)

  const setRefs = React.useCallback(
    (node: React.ElementRef<typeof PopoverPrimitive.Content> | null) => {
      if (cleanupRef.current) {
        cleanupRef.current()
        cleanupRef.current = null
      }

      if (node) {
        // Radix Dialog's RemoveScroll blocks wheel/touchmove on portaled elements outside DialogContent.
        const stopPropagation = (event: Event) => {
          event.stopPropagation()
        }
        node.addEventListener("wheel", stopPropagation, { passive: true })
        node.addEventListener("touchmove", stopPropagation, { passive: true })
        cleanupRef.current = () => {
          node.removeEventListener("wheel", stopPropagation)
          node.removeEventListener("touchmove", stopPropagation)
        }
      }

      if (typeof ref === "function") {
        ref(node)
      } else if (ref) {
        ref.current = node
      }
    },
    [ref]
  )

  return (
    <PopoverPrimitive.Portal>
      <PopoverPrimitive.Content
        ref={setRefs}
        align={align}
        sideOffset={sideOffset}
        className={cn(
          "z-[var(--z-popover)] w-72 origin-[var(--radix-popover-content-transform-origin)] rounded-lg border border-border bg-surface p-4 text-foreground shadow-md outline-none overscroll-contain",
          "data-[state=open]:animate-[popover-in_150ms_cubic-bezier(0.23,1,0.32,1)]",
          "data-[state=closed]:animate-[popover-out_120ms_cubic-bezier(0.23,1,0.32,1)]",
          className
        )}
        {...props}
      />
    </PopoverPrimitive.Portal>
  )
})
PopoverContent.displayName = PopoverPrimitive.Content.displayName

export { Popover, PopoverTrigger, PopoverContent }
