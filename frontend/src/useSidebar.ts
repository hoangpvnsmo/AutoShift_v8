import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";

const preference = "autoshift.sidebar.collapsed";

export function useSidebar() {
  const smallScreen = window.matchMedia(
    "(max-width: 760px), (max-width: 1000px) and (max-height: 540px) and (pointer: coarse)",
  );
  const mobile = ref(smallScreen.matches);
  const drawerOpen = ref(false);
  const collapsed = ref(false);
  const toggleButton = ref<HTMLButtonElement>();
  const closeButton = ref<HTMLButtonElement>();
  try {
    collapsed.value = localStorage.getItem(preference) === "1";
  } catch {
    // Storage may be blocked. In that case keep the preference in memory.
  }
  const expanded = computed(() =>
    mobile.value ? drawerOpen.value : !collapsed.value,
  );
  const menuLabel = computed(() =>
    expanded.value ? "Thu gọn menu" : "Mở menu",
  );

  function toggleMenu() {
    if (mobile.value) {
      drawerOpen.value = true;
      return;
    }
    collapsed.value = !collapsed.value;
    try {
      localStorage.setItem(preference, collapsed.value ? "1" : "0");
    } catch {
      // Browsing still works without persistent storage.
    }
  }
  function closeDrawer() {
    drawerOpen.value = false;
  }
  function resize() {
    mobile.value = smallScreen.matches;
    closeDrawer();
  }
  watch(drawerOpen, async (open) => {
    await nextTick();
    (open ? closeButton : toggleButton).value?.focus({ preventScroll: true });
  });
  onMounted(() => smallScreen.addEventListener("change", resize));
  onBeforeUnmount(() => smallScreen.removeEventListener("change", resize));
  return {
    mobile,
    expanded,
    drawerOpen,
    menuLabel,
    toggleButton,
    closeButton,
    toggleMenu,
    closeDrawer,
  };
}
