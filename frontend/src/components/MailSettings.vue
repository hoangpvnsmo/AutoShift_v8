<script setup lang="ts">
import { ref, onMounted } from "vue";
import { api } from "../api";
import { fail, notify } from "../state";
type Settings = {
  sender: string;
  link: string;
  name: string;
  enabled: boolean;
  configured: boolean;
  environment: boolean;
};
const saved = ref<Settings>();
const form = ref<Settings>();
const password = ref("");
const busy = ref(false);
const secure =
  location.protocol === "https:" ||
  ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
async function update(save = false) {
  busy.value = true;
  try {
    const data = await api<Settings>(
      "/mail",
      save ? "PUT" : "GET",
      save
        ? {
            sender: form.value?.sender,
            link: form.value?.link,
            name: form.value?.name,
            enabled: form.value?.enabled,
            password: password.value,
          }
        : undefined,
    );
    saved.value = data;
    form.value = { ...data };
    password.value = "";
    if (save) notify("Đã lưu cấu hình email.");
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
async function test() {
  busy.value = true;
  try {
    await api("/mail/test", "POST");
    notify("Đã gửi thư thử đến " + saved.value?.sender);
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
onMounted(() => update());
</script>
<template>
  <form v-if="form && saved" class="panel" @submit.prevent="update(true)">
    <div class="panel-toolbar">
      <h2>Thông báo email</h2>
      <label class="checkbox-line"
        ><input type="checkbox" v-model="form.enabled" />Gửi ngay khi thay đổi
        lịch chính thức</label
      >
    </div>
    <div class="mail-body">
      <div class="form-grid">
        <label
          >Gmail gửi<input
            type="email"
            v-model.trim="form.sender"
            :required="form.enabled"
            autocomplete="off"
        /></label>
        <label
          >Tên hiển thị<input v-model.trim="form.name" maxlength="80" required
        /></label>
        <label v-if="!form.environment"
          >Mật khẩu ứng dụng<input
            type="password"
            autocomplete="new-password"
            v-model="password"
            :disabled="!secure"
            :placeholder="
              saved.configured && saved.sender === form.sender
                ? 'Đã lưu · để trống để giữ nguyên'
                : '16 ký tự'
            "
        /></label>
        <label
          >Địa chỉ web AutoShift (tùy chọn)<input
            type="url"
            v-model.trim="form.link"
            placeholder="http://ten-may-chu:8008"
        /></label>
      </div>
      <p class="form-hint" v-if="form.environment">
        Mật khẩu do máy chủ quản lý.
      </p>
      <p class="form-hint" v-else-if="!secure">
        Đặt mật khẩu trên máy chủ qua localhost hoặc dùng HTTPS.
      </p>
      <p class="form-hint">
        Người có ca thay đổi và người được chọn trong Nhân sự sẽ nhận thư. Khi
        tắt, thư đang chờ sẽ tạm dừng. Các thay đổi mới trong thời gian tắt sẽ
        không được gửi.
      </p>
      <div class="actions">
        <button
          type="button"
          class="button"
          :disabled="
            busy ||
            !saved.configured ||
            !!password ||
            saved.sender !== form.sender ||
            saved.name !== form.name
          "
          @click="test"
        >
          Gửi thử đến Gmail gửi
        </button>
        <button class="button primary" :disabled="busy">
          Lưu cấu hình email
        </button>
      </div>
    </div>
  </form>
</template>
<style scoped>
.mail-body {
  padding: 16px;
  display: grid;
  gap: 12px;
}
</style>
