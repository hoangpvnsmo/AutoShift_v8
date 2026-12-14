<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  CirclePlus,
  Clock3,
  Pencil,
  Search,
  ShieldCheck,
  Star,
  Trash2,
  UserRoundPlus,
} from "lucide-vue-next";
import { api } from "../api";
import { admin, fail, notify, roleLabels, state } from "../state";
import type { Person, PersonnelData } from "../types";
import Modal from "../components/Modal.vue";
import MonthPicker from "../components/MonthPicker.vue";
const data = ref<PersonnelData | null>(null);
const search = ref("");
const filter = ref("all");
const dialog = ref<"person" | "account" | null>(null);
const busy = ref(false);
const editing = ref<Person>();
const form = reactive({
  employee_id: 1,
  email: "",
  job_title: "",
  notify_all_swaps: false,
  name: "",
  role: "SHIFT",
  leader: false,
  can_night: true,
  can_morning: true,
  can_afternoon: true,
  admin_support: false,
  admin_holiday_support: false,
  effective_from: `${state.month}-01`,
});
const account = reactive({
  username: "",
  password: "",
  name: "",
  role: "employee",
  employee_id: null as number | null,
});
async function load() {
  try {
    data.value = await api<PersonnelData>(
      `/years/${state.year}/personnel?month=${state.month}`,
    );
  } catch (e) {
    fail(e);
  }
}
watch(() => [state.year, state.month, state.refresh], load, {
  immediate: true,
});
const people = computed(
  () =>
    data.value?.people
      .filter(
        (p) =>
          (filter.value === "all" || p.role === filter.value) &&
          `${p.id} ${p.name} ${p.job_title || ""} ${p.email || ""}`
            .toLocaleLowerCase("vi")
            .includes(search.value.toLocaleLowerCase("vi")),
      )
      .sort((a, b) => a.id - b.id) || [],
);
function edit(person?: Person) {
  editing.value = person;
  const nextId =
    Math.max(
      0,
      ...(data.value?.people.map((p) => p.id) || []),
      ...(data.value?.pending.map((p) => p.person.employee_id) || []),
    ) + 1;
  Object.assign(form, {
    employee_id: person?.id || nextId,
    name: person?.name || "",
    email: person?.email || "",
    job_title: person?.job_title || "",
    notify_all_swaps: !!person?.notify_all_swaps,
    role: person?.role || "INACTIVE",
    leader: !!person?.leader,
    can_night: person && !person.standalone ? !!person.can_night : true,
    can_morning: person && !person.standalone ? !!person.can_morning : true,
    can_afternoon: person && !person.standalone ? !!person.can_afternoon : true,
    admin_support: !!person?.admin_support,
    admin_holiday_support: !!person?.admin_holiday_support,
    effective_from: `${state.month}-01`,
  });
  dialog.value = "person";
}
async function savePerson() {
  busy.value = true;
  try {
    if (
      !editing.value &&
      (data.value?.people.some((p) => p.id === form.employee_id) ||
        data.value?.pending.some(
          (p) => p.person.employee_id === form.employee_id,
        ))
    )
      throw new Error("ID đã tồn tại hoặc đang chờ Replan. Hãy chọn ID khác.");
    const saved = await api<{
      profile: boolean;
      schedule: "pending" | "applied" | "unchanged";
    }>(`/years/${state.year}/personnel`, "POST", form);
    dialog.value = null;
    state.refresh++;
    notify(
      saved.schedule === "pending"
        ? (saved.profile && editing.value ? "Đã lưu hồ sơ. " : "") +
            "Thay đổi xếp lịch đang chờ Replan."
        : saved.schedule === "applied"
          ? "Đã cập nhật danh sách điều độ viên."
          : saved.profile
            ? "Đã cập nhật hồ sơ. Không cần Replan."
            : "Không có thay đổi.",
    );
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
async function remove(id: number) {
  try {
    await api(`/personnel-changes/${id}`, "DELETE");
    state.refresh++;
    notify("Đã hủy thay đổi chờ áp dụng.");
  } catch (e) {
    fail(e);
  }
}
async function createAccount() {
  busy.value = true;
  try {
    await api("/accounts", "POST", account);
    dialog.value = null;
    account.password = "";
    await load();
    notify("Đã tạo tài khoản. Nhân viên chỉ được đăng ký cho ID đã liên kết.");
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="page">
    <div class="panel">
      <div class="panel-toolbar">
        <MonthPicker />
        <div class="search-field">
          <Search :size="16" /><input
            v-model="search"
            placeholder="Tên, ID, chức danh…"
            aria-label="Tìm nhân sự"
          />
        </div>
        <select v-model="filter" aria-label="Lọc hình thức đi ca">
          <option value="all">Tất cả hình thức</option>
          <option v-for="(label, role) in roleLabels" :key="role" :value="role">
            {{ label }}
          </option></select
        ><span class="muted push-right">{{ people.length }} người</span>
        <div v-if="admin" class="actions">
          <button class="button" @click="dialog = 'account'">
            <ShieldCheck :size="16" />Tạo tài khoản
          </button>
          <button class="button primary" @click="edit()">
            <UserRoundPlus :size="16" />Thêm nhân sự
          </button>
        </div>
      </div>
      <div class="table-scroll">
        <table class="data-table personnel-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Họ và tên</th>
              <th>Chức danh</th>
              <th>Hình thức đi ca</th>
              <th>Phụ trách</th>
              <th>Ca đêm</th>
              <th>Ca ngày</th>
              <th>Ca chiều</th>
              <th>Hỗ trợ thường</th>
              <th>Hỗ trợ lễ</th>
              <th>Hiệu lực từ</th>
              <th v-if="admin">Email</th>
              <th v-if="admin" title="Nhận thông báo mọi lần đổi ca chính thức">
                Nhận tất cả
              </th>
              <th v-if="admin"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="person in people" :key="person.id">
              <td>{{ person.id }}</td>
              <td>
                <strong>{{ person.name }}</strong>
              </td>
              <td>{{ person.job_title || "—" }}</td>
              <td>
                <span
                  class="badge"
                  :class="person.role === 'SHIFT' ? 'planned' : 'neutral'"
                  >{{ roleLabels[person.role] }}</span
                >
              </td>
              <td v-if="person.role === 'INACTIVE'" colspan="6" class="muted">
                —
              </td>
              <template v-else>
                <td>
                  <Star
                    v-if="person.leader"
                    :size="15"
                    class="leader-star"
                    fill="currentColor"
                  /><span v-else class="muted">—</span>
                </td>
                <td>
                  <span
                    :class="person.can_night ? 'permission-yes' : 'muted'"
                    >{{ person.can_night ? "Có" : "—" }}</span
                  >
                </td>
                <td>
                  <span
                    :class="person.can_morning ? 'permission-yes' : 'muted'"
                    >{{ person.can_morning ? "Có" : "—" }}</span
                  >
                </td>
                <td>
                  <span
                    :class="person.can_afternoon ? 'permission-yes' : 'muted'"
                    >{{ person.can_afternoon ? "Có" : "—" }}</span
                  >
                </td>
                <td>{{ person.admin_support ? "Có" : "—" }}</td>
                <td>{{ person.admin_holiday_support ? "Có" : "—" }}</td>
              </template>
              <td>{{ person.starts_on || "—" }}</td>
              <td v-if="admin">{{ person.email || "—" }}</td>
              <td v-if="admin">{{ person.notify_all_swaps ? "Có" : "—" }}</td>
              <td v-if="admin">
                <button
                  class="icon-button"
                  :aria-label="`Sửa ${person.name}`"
                  @click="edit(person)"
                >
                  <Pencil :size="15" />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer class="panel-footer">
        Chức danh và hình thức đi ca được quản lý độc lập. Người không tham gia
        đi ca vẫn có thể nhận thông báo.
      </footer>
    </div>
    <div v-if="data?.pending.length" class="panel">
      <div class="panel-toolbar">
        <Clock3 :size="17" />
        <h2>Thay đổi chờ lập lại kế hoạch</h2>
        <span class="badge draft">{{ data.pending.length }}</span>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Họ và tên</th>
              <th>Hình thức đi ca mới</th>
              <th>Ngày hiệu lực</th>
              <th>Trạng thái</th>
              <th v-if="admin"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="change in data.pending" :key="change.id">
              <td>
                {{ change.person.name }} · #{{ change.person.employee_id }}
              </td>
              <td>{{ roleLabels[change.person.role] }}</td>
              <td>{{ change.effective_from }}</td>
              <td>Chờ Replan</td>
              <td v-if="admin">
                <button
                  class="button small danger subtle"
                  @click="remove(change.id)"
                >
                  Hủy thay đổi
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <div v-if="admin && data?.accounts.length" class="panel">
      <div class="panel-toolbar"><h2>Tài khoản ứng dụng</h2></div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Tên đăng nhập</th>
              <th>Họ tên</th>
              <th>Quyền ứng dụng</th>
              <th>ID nhân sự</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="user in data.accounts" :key="user.id">
              <td>{{ user.username }}</td>
              <td>{{ user.name }}</td>
              <td>
                {{
                  {
                    admin: "Quản lý",
                    employee: "Nhân viên",
                    viewer: "Chỉ xem",
                  }[user.role]
                }}
              </td>
              <td>{{ user.employee_id || "—" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <Modal
      v-if="dialog === 'person'"
      :title="`${editing ? 'Cập nhật' : 'Thêm'} nhân sự`"
      @close="dialog = null"
      ><form class="person-editor" @submit.prevent="savePerson">
        <strong>Thông tin cá nhân</strong>
        <div class="form-grid">
          <label
            >ID nhân sự<input
              v-model.number="form.employee_id"
              :readonly="!!editing"
              type="number"
              min="1"
              required /></label
          ><label
            >Họ và tên<input
              v-model="form.name"
              required
              maxlength="120" /></label
          ><label
            >Chức danh<input
              v-model.trim="form.job_title"
              maxlength="120"
              placeholder="Ví dụ Trưởng phòng" /></label
          ><label
            >Email<input
              v-model.trim="form.email"
              type="email"
              :required="form.notify_all_swaps"
              maxlength="254"
              :placeholder="
                form.notify_all_swaps ? 'Bắt buộc' : 'Không bắt buộc'
              "
          /></label>
        </div>
        <label class="checkbox-line"
          ><input type="checkbox" v-model="form.notify_all_swaps" />Nhận thông
          báo tất cả lần đổi ca chính thức</label
        >
        <p class="form-hint">
          Hồ sơ áp dụng cho năm {{ state.year }}. Chức danh không thay đổi quyền
          đăng nhập hay quyền phụ trách ca. Gửi email khi quản lý bật thông báo
          trong Cấu hình.
        </p>
        <strong>Thông tin xếp lịch</strong>
        <div class="form-grid">
          <label
            >Hình thức đi ca<select v-model="form.role">
              <option
                v-for="(label, role) in roleLabels"
                :key="role"
                :value="role"
              >
                {{ label }}
              </option>
            </select></label
          ><label
            v-if="form.role !== 'INACTIVE' || (editing && !editing.standalone)"
            >Hiệu lực từ<input
              v-model="form.effective_from"
              type="date"
              required
            /><span class="form-hint"
              >Từ ngày đầu tháng, chỉ áp dụng cho thông tin xếp lịch.</span
            ></label
          >
        </div>
        <div v-if="form.role !== 'INACTIVE'" class="permission-grid">
          <label class="checkbox-line"
            ><input v-model="form.leader" type="checkbox" />Người phụ
            trách</label
          ><label class="checkbox-line"
            ><input v-model="form.can_night" type="checkbox" />Đi ca đêm</label
          ><label class="checkbox-line"
            ><input v-model="form.can_morning" type="checkbox" />Đi ca
            ngày</label
          ><label class="checkbox-line"
            ><input v-model="form.can_afternoon" type="checkbox" />Đi ca
            chiều</label
          ><label v-if="form.role === 'ADMIN'" class="checkbox-line"
            ><input v-model="form.admin_support" type="checkbox" />Hỗ trợ ngày
            thường</label
          ><label v-if="form.role === 'ADMIN'" class="checkbox-line"
            ><input v-model="form.admin_holiday_support" type="checkbox" />Hỗ
            trợ ngày lễ</label
          >
        </div>
        <div
          v-if="form.role === 'INACTIVE' && (!editing || editing.standalone)"
          class="inline-note"
        >
          Chỉ lưu hồ sơ nhân sự. Người này không tham gia lập lịch và không cần
          Replan.
        </div>
        <div v-else class="inline-note">
          Hồ sơ được lưu ngay. Khi đã có kế hoạch năm, thay đổi hình thức hoặc
          quyền đi ca sẽ chờ Replan.
        </div>
        <div class="dialog-footer">
          <button type="button" class="button" @click="dialog = null">
            Hủy</button
          ><button class="button primary" :disabled="busy">Lưu thay đổi</button>
        </div>
      </form></Modal
    >
    <Modal
      v-if="dialog === 'account'"
      title="Tạo tài khoản ứng dụng"
      @close="dialog = null"
      ><form @submit.prevent="createAccount">
        <div class="form-grid">
          <label
            >Tên đăng nhập<input
              v-model="account.username"
              required
              autocomplete="off"
              pattern="[a-zA-Z0-9_.-]+" /></label
          ><label>Họ tên<input v-model="account.name" required /></label
          ><label
            >Quyền ứng dụng<select v-model="account.role">
              <option value="employee">Nhân viên</option>
              <option value="viewer">Chỉ xem</option>
              <option value="admin">Quản lý</option>
            </select></label
          ><label
            >ID nhân sự<select
              v-model="account.employee_id"
              :required="account.role === 'employee'"
            >
              <option :value="null">Không liên kết</option>
              <option v-for="p in data?.people" :key="p.id" :value="p.id">
                {{ p.id }} · {{ p.name }}
              </option>
            </select></label
          >
        </div>
        <label
          >Mật khẩu<input
            v-model="account.password"
            type="password"
            minlength="10"
            required
            autocomplete="new-password"
          /><span class="form-hint"
            >Ít nhất 10 ký tự. Quyền ứng dụng tách biệt với nhóm đi ca.</span
          ></label
        >
        <div class="dialog-footer">
          <button class="button primary" :disabled="busy">Tạo tài khoản</button>
        </div>
      </form></Modal
    >
  </section>
</template>

<style scoped>
.person-editor label {
  margin: 8px 0;
}
.person-editor input[readonly] {
  background: var(--primary-soft);
}
</style>
