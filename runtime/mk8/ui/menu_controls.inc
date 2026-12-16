    header("Button prompts");
    {
        const Mk8MenuOption &prompts = *mk8_menu_option(MK8_MENU_PROMPTS);
        char auto_name[64];
        snprintf(auto_name, sizeof auto_name, "Auto (%s)", prompts.names[1 + input_pad_family() % 3]);
        const char *names[] = {auto_name, prompts.names[1], prompts.names[2], prompts.names[3]};
        choice(prompts.label, prompts.choice, names, prompts.count);
    }
    {
        const Mk8MenuOption &rumble = *mk8_menu_option(MK8_MENU_RUMBLE_INTENSITY);
        int percent = mk8_rumble_slider_percent();
        if (opt_int(rumble.label, &percent, 0, MK8_RUMBLE_MAX, MK8_RUMBLE_STEP, mk8_rumble_slider_default(), "%d%%", rumble.help, NULL))
            mk8_rumble_set_intensity(percent);
    }
#ifdef _WIN32
    {
        const Mk8MenuOption &hd = *mk8_menu_option(MK8_MENU_DUALSENSE_HD);
        int requested = __atomic_load_n(hd.toggle, __ATOMIC_RELAXED);
        const bool verified = g_settings.dualsense_verified;
        const char *names[] = {mk8_dualsense_value(false, verified), mk8_dualsense_value(true, verified)};
        if (opt_choice(hd.label, &requested, names, 2, 0, mk8_dualsense_help(requested, verified)))
            __atomic_store_n(hd.toggle, requested != 0, __ATOMIC_RELAXED);
    }
#endif
    {
        const Mk8MenuOption &deadzone = *mk8_menu_option(MK8_MENU_STICK_DEADZONE);
        int percent = mk8_stick_deadzone_percent();
        if (opt_int(deadzone.label, &percent, 0, MK8_STICK_DEADZONE_MAX, 1, MK8_STICK_DEADZONE_DEFAULT, "%d%%", deadzone.help, NULL))
            mk8_set_stick_deadzone(percent);
    }
    {
        const Mk8MenuOption &home = *mk8_menu_option(MK8_MENU_HOME_OPENS_MENU);
        opt_toggle(home.label, home.toggle, home.default_index != 0, home.help);
    }
    ImGui::Spacing();
    header("System language");
    {
        const Mk8MenuOption &language = *mk8_menu_option(MK8_MENU_LANGUAGE);
        char auto_name[64];
        snprintf(auto_name, sizeof auto_name, "Auto (%s)", settings_language_name());
        const char *names[N_LANGUAGES];
        names[0] = auto_name;
        for (int i = 1; i < language.count; ++i) names[i] = language.names[i];
        ImGui::BeginDisabled(!mk8_menu_option_enabled(MK8_MENU_LANGUAGE, mk8_settings_values_main_menu()));
        if (choice(language.label, language.choice, names, language.count)) settings_save();
        ImGui::EndDisabled();
    }
