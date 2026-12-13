<script setup lang="ts">
import { ref, onMounted } from "vue";
import { api } from "../../api";
import { notify, fail } from "../../state";
import type { Policy } from "../../types";
const policy = ref<Policy>();
const channels = ["proposed", "official"] as const;
const labels = {
  staffing: "Đủ người mỗi ca",
  leader: "Điều độ viên phụ trách",
  overlap: "Gối ca",
};
const modes = { block: "Bắt buộc", warn: "Cảnh báo", off: "Tắt" };
const fields = {
  headcount: "Số người chính xác mỗi ca",
  leaders: "Phụ trách tối thiểu",
  partners: "Người gối ca tối thiểu",
};
const error = ref("");
onMounted(async () => {
  try {
    policy.value = await api("/operations/policy");
  } catch (e) {
    fail(e);
  }
});
async function save() {
  if (!policy.value) return;
  try {
    error.value = "";
    const payload = JSON.parse(JSON.stringify(policy.value), (_, v) =>
      v === "" ? null : v,
    );
    policy.value = await api<Policy>("/operations/policy", "PUT", payload);
    notify("Đã lưu quy tắc vận hành.");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
function reset() {
  if (!policy.value) return;
  for (const k of channels)
    policy.value[k] = {
      staffing: "block",
      leader: "block",
      overlap: "block",
      leaders: null,
      headcount: null,
      partners: 1,
    };
  policy.value.confirm_swaps = false;
}
</script>
<template>
  <form v-if="policy" class="panel" @submit.prevent="save">
    <div class="panel-toolbar">
      <h2>Kiểm tra lịch vận hành</h2>
      <button type="button" class="button push-right" @click="reset">
        Khôi phục mặc định</button
      ><button class="button primary">Lưu quy tắc vận hành</button>
    </div>
    <div class="op-pad">
      <p class="muted">
        Để trống số người và phụ trách để theo định biên từng ngày. Ba quy tắc
        này chỉ áp dụng cho lịch dự kiến và chính thức.
      </p>
      <div class="op-columns">
        <fieldset v-for="k in channels" :key="k">
          <legend>
            {{ k === "official" ? "Lịch chính thức" : "Lịch dự kiến" }}
          </legend>
          <label v-for="(name, id) in labels" :key="id"
            >{{ name
            }}<select v-model="policy[k][id]">
              <option v-for="(title, mode) in modes" :value="mode">
                {{ title }}
              </option>
            </select></label
          >
          <label v-for="(name, id) in fields" :key="id"
            >{{ name
            }}<input
              type="number"
              v-model.number="policy[k][id]"
              :required="id === 'partners'"
              :min="id === 'leaders' ? 0 : 1"
              max="100"
              placeholder="Theo từng ca"
          /></label>
        </fieldset>
      </div>
      <label class="checkbox-line"
        ><input type="checkbox" v-model="policy.confirm_swaps" />Yêu cầu xác
        nhận từ những người liên quan khi đổi ca</label
      >
      <p class="form-hint">
        Nếu bật, mỗi người được đổi cần tài khoản liên kết để xác nhận. Người đề
        nghị có thể hủy yêu cầu.
      </p>
      <p class="error-message" v-if="error">{{ error }}</p>
    </div>
  </form>
</template>
