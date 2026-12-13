<script setup lang="ts">
import AppBrand from "./components/AppBrand.vue";
import {
  computed,
  defineAsyncComponent,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import {
  ChartColumn,
  CalendarDays,
  CalendarClock,
  UserRound,
  CalendarRange,
  CheckCircle2,
  Eye,
  ClipboardList,
  Clock3,
  History,
  LoaderCircle,
  LogOut,
  Menu,
  Maximize2,
  Minimize2,
  Scale,
  Settings2,
  ShieldCheck,
  TrendingUp,
  Users,
  X,
} from "lucide-vue-next";
import { useSidebar } from "./useSidebar";
import { api, ApiError, setCsrf } from "./api";
import {
  admin,
  canView,
  fail,
  loadBootstrap,
  navigate,
  state,
  toast,
} from "./state";
import type { Page, User } from "./types";
import JobMonitor from "./components/JobMonitor.vue";
const views = {
  schedule: defineAsyncComponent(
    () => import("./views/OfficialScheduleView.vue"),
  ),
  proposed: defineAsyncComponent(
    () => import("./views/ProposedScheduleView.vue"),
  ),
  account: defineAsyncComponent(() => import("./views/AccountView.vue")),
  monthly: defineAsyncComponent(() => import("./views/MonthlyView.vue")),
  annual: defineAsyncComponent(() => import("./views/AnnualView.vue")),
  personnel: defineAsyncComponent(() => import("./views/PersonnelView.vue")),
  settings: defineAsyncComponent(() => import("./views/SettingsView.vue")),
  overtime: defineAsyncComponent(() => import("./views/OvertimeView.vue")),
  reports: defineAsyncComponent(() => import("./views/ReportsView.vue")),
  history: defineAsyncComponent(() => import("./views/HistoryView.vue")),
};
const navigation = [
  { id: "schedule" as Page, label: "Lịch chính thức", icon: CalendarDays },
  { id: "proposed" as Page, label: "Lịch dự kiến", icon: CalendarClock },
  {
    id: "monthly" as Page,
    label: "Kế hoạch tháng",
    icon: ClipboardList,
  },
  {
    id: "annual" as Page,
    label: "Kế hoạch năm",
    icon: CalendarRange,
  },
  { id: "personnel" as Page, label: "Điều độ viên", icon: Users },
  {
    id: "settings" as Page,
    label: "Cấu hình",
    icon: Settings2,
  },
  { id: "overtime" as Page, label: "Thêm giờ", icon: Clock3 },
  { id: "reports" as Page, label: "Thống kê", icon: ChartColumn },
  {
    id: "history" as Page,
    label: "Lịch sử",
    icon: History,
  },
  { id: "account" as Page, label: "Thông tin cá nhân", icon: UserRound },
];
const booting = ref(true);
const setup = ref(false);
const networkError = ref("");
const authError = ref("");
const busy = ref(false);
const {
  mobile,
  expanded,
  drawerOpen,
  menuLabel,
  toggleButton,
  closeButton,
  toggleMenu,
  closeDrawer,
} = useSidebar();
const tableOnly = ref(false);
watch([mobile, () => state.page, () => state.month], () => {
  tableOnly.value = false;
});
const showJobMonitor = computed(
  () => admin.value && (state.page === "monthly" || state.page === "annual"),
);
const form = reactive({ username: "", password: "", name: "" });
async function boot() {
  booting.value = true;
  networkError.value = "";
  try {
    setup.value = (
      await api<{ setup_required: boolean }>("/auth/state")
    ).setup_required;
    if (!setup.value) {
      try {
        const found = await api<{ user: User; csrf: string }>("/auth/me");
        setCsrf(found.csrf);
        await loadBootstrap();
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 401)) throw e;
      }
    }
  } catch (e) {
    networkError.value =
      e instanceof Error ? e.message : "Không kết nối được backend.";
  } finally {
    booting.value = false;
  }
}
onMounted(boot);
async function login() {
  busy.value = true;
  authError.value = "";
  try {
    const found = await api<{ user: User; csrf: string }>(
      setup.value ? "/auth/setup" : "/auth/login",
      "POST",
      setup.value ? form : { username: form.username, password: form.password },
    );
    setCsrf(found.csrf);
    form.password = "";
    setup.value = false;
    await loadBootstrap();
  } catch (e) {
    authError.value = e instanceof Error ? e.message : "Không đăng nhập được.";
  } finally {
    busy.value = false;
  }
}
async function logout() {
  closeDrawer();
  try {
    await api("/auth/logout", "POST");
    state.user = null;
    state.jobs = [];
    setCsrf("");
    navigate("schedule");
  } catch (e) {
    fail(e);
  }
}
function go(page: Page) {
  navigate(page);
  closeDrawer();
}
</script>
<template>
  <div v-if="booting" class="startup-screen">
    <LoaderCircle :size="28" class="spin" /><span>Đang kết nối AutoShift…</span>
  </div>
  <div v-else-if="!state.user" class="auth-screen">
    <div class="auth-story">
      <div class="brand">
        <AppBrand />
      </div>
      <div class="auth-copy">
        <span class="eyebrow">KẾ HOẠCH RÕ RÀNG. VẬN HÀNH CHỦ ĐỘNG.</span>
        <h1>
          <span>Mỗi ca trực bình yên,</span>
          <span>triệu ánh đèn tỏa sáng.</span>
        </h1>
        <p>
          Lịch năm, đăng ký tháng và lịch chính thức trong một không gian làm
          việc.
        </p>
        <div class="auth-flow" aria-label="Công bằng, Minh bạch, Hiệu quả">
          <span><Scale :size="18" aria-hidden="true" />Công bằng</span>
          <span><Eye :size="18" aria-hidden="true" />Minh bạch</span>
          <span><TrendingUp :size="18" aria-hidden="true" />Hiệu quả</span>
        </div>
      </div>
      <span class="auth-footer"
        >AutoShift Web v8 · Lõi tối ưu Python độc lập</span
      >
    </div>
    <main class="auth-form-area">
      <div class="auth-form">
        <span class="eyebrow">CHÀO MỪNG ĐẾN AUTOSHIFT</span>
        <h2>{{ setup ? "Thiết lập lần đầu" : "Đăng nhập" }}</h2>
        <p class="muted">
          {{
            setup
              ? "Tạo tài khoản quản lý cho ứng dụng trên máy này."
              : "Đăng nhập để xem lịch và đăng ký tháng của bạn."
          }}
        </p>
        <div v-if="networkError" class="error-message" role="alert">
          {{ networkError
          }}<button class="button" @click="boot">Kết nối lại</button>
        </div>
        <form v-else @submit.prevent="login">
          <label v-if="setup"
            >Họ và tên<input
              v-model="form.name"
              required
              autocomplete="name"
              placeholder="Tên người quản lý" /></label
          ><label
            >Tên đăng nhập<input
              v-model="form.username"
              required
              autocomplete="username"
              pattern="[a-zA-Z0-9_.-]+"
              placeholder="Tên đăng nhập" /></label
          ><label
            >Mật khẩu<input
              v-model="form.password"
              type="password"
              required
              :minlength="setup ? 10 : 1"
              :autocomplete="setup ? 'new-password' : 'current-password'"
              :placeholder="setup ? 'Ít nhất 10 ký tự' : 'Mật khẩu của bạn'"
          /></label>
          <div v-if="authError" class="error-message" role="alert">
            {{ authError }}
          </div>
          <button class="button primary auth-submit" :disabled="busy">
            <LoaderCircle v-if="busy" :size="16" class="spin" />{{
              setup ? "Tạo tài khoản & bắt đầu" : "Đăng nhập"
            }}
          </button>
        </form>
        <p class="auth-note">
          <ShieldCheck :size="16" />Quyền đăng ký, sửa và công bố lịch được kiểm
          tra tại backend.
        </p>
      </div>
    </main>
  </div>
  <div
    v-else
    class="app-shell"
    :class="{ 'menu-hidden': !expanded }"
    @keydown.esc="closeDrawer"
  >
    <button
      v-if="drawerOpen"
      tabindex="-1"
      class="sidebar-backdrop"
      aria-label="Đóng menu"
      @click="closeDrawer"
    ></button>
    <aside
      id="main-sidebar"
      class="sidebar"
      :inert="!expanded"
      :aria-hidden="!expanded"
    >
      <button
        v-if="drawerOpen"
        class="icon-button drawer-close"
        ref="closeButton"
        aria-label="Đóng điều hướng"
        @click="closeDrawer"
      >
        <X :size="18" />
      </button>
      <a class="brand" href="#schedule" @click.prevent="go('schedule')"
        ><AppBrand
      /></a>
      <nav aria-label="Điều hướng chính">
        <template v-for="item in navigation" :key="item.id"
          ><button
            v-if="canView(item.id)"
            :class="['nav-item', { active: state.page === item.id }]"
            :aria-current="state.page === item.id ? 'page' : undefined"
            @click="go(item.id)"
          >
            <component :is="item.icon" :size="18" /><span>{{
              item.label
            }}</span>
          </button></template
        >
      </nav>
      <div class="sidebar-bottom">
        <div class="connection-status">
          <span></span
          >{{ state.connected ? "Đã kết nối máy chủ" : "Đang kết nối lại…" }}
        </div>
        <span class="sidebar-meta">SQLite · Python CP-SAT · v8.6</span>
        <div class="sidebar-account">
          <div class="avatar">
            {{ state.user.name.slice(0, 1).toUpperCase() }}
          </div>
          <div>
            <strong>{{ state.user.name }}</strong
            ><span>{{
              { admin: "Quản lý", employee: "Nhân viên", viewer: "Chỉ xem" }[
                state.user.role
              ]
            }}</span>
          </div>
          <button
            class="icon-button"
            aria-label="Đăng xuất"
            title="Đăng xuất"
            @click="logout"
          >
            <LogOut :size="17" />
          </button>
        </div>
      </div>
    </aside>
    <div
      class="workspace"
      :class="{ 'table-only': tableOnly }"
      :inert="drawerOpen"
      @keydown.esc="tableOnly = false"
    >
      <header class="workspace-header">
        <button
          v-if="!tableOnly"
          ref="toggleButton"
          class="icon-button menu-toggle"
          aria-controls="main-sidebar"
          :aria-expanded="expanded"
          :aria-label="menuLabel"
          :title="menuLabel"
          @click="toggleMenu"
        >
          <Menu :size="21" />
        </button>
        <JobMonitor v-if="showJobMonitor" />
        <span v-if="!showJobMonitor || tableOnly" class="workspace-title"
          ><template v-if="!tableOnly">NSMO <span>·</span> </template>
          {{ navigation.find((item) => item.id === state.page)?.label }}
          <template v-if="tableOnly">
            · Tháng {{ state.month.slice(5) }}/{{ state.year }}</template
          >
        </span>
        <button
          v-if="mobile"
          class="icon-button expand-table"
          :aria-label="tableOnly ? 'Thu nhỏ bảng lịch' : 'Mở rộng bảng lịch'"
          :aria-pressed="tableOnly"
          @click="tableOnly = !tableOnly"
        >
          <Minimize2 v-if="tableOnly" :size="19" /><Maximize2
            v-else
            :size="19"
          />
          <span v-if="tableOnly">Thu nhỏ</span>
        </button>
      </header>
      <div class="workspace-content">
        <component :is="views[state.page]" v-if="canView(state.page)" />
        <div v-else class="empty-state">Chức năng dành cho người quản lý.</div>
        <footer class="workspace-footer">
          <span>AutoShift · Quản lý lịch trực</span
          ><span>Lưu tại máy chủ · Lõi Python chạy độc lập</span>
        </footer>
      </div>
    </div>
  </div>
  <div
    v-if="toast.message"
    :class="['toast', { error: toast.error }]"
    :role="toast.error ? 'alert' : 'status'"
  >
    <CheckCircle2 v-if="!toast.error" :size="19" /><span>{{
      toast.message
    }}</span
    ><button
      class="icon-button"
      aria-label="Đóng thông báo"
      @click="toast.message = ''"
    >
      <X :size="17" />
    </button>
  </div>
</template>
