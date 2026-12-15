#define PAM_SM_PASSWORD 1
#include "mirte_pam.h"
#include <ctype.h>
#include <locale.h>
PAM_EXTERN int pam_sm_chauthtok(pam_handle_t *pamh, int flags, int argc,
                                const char **argv) {
  if (flags & PAM_PRELIM_CHECK) {
    return PAM_SUCCESS;
  }
  char *pwd;
  char *user;
  int r = pam_get_item(pamh, PAM_AUTHTOK, (const void **)&pwd);
  pam_get_item(pamh, PAM_USER, (const void **)&user);
  savePassword(user, pwd);
  return PAM_SUCCESS;
}

void savePassword(char *username, char *passwd) {
  // Don't show anything when it is not the mirte user
  if (strcmp(username, mirte_username) != 0) {
    return;
  }
  // filter out string with non-ASCII characters, only allow a-zA-Z0-9
  // and some special characters
  char *new_passwd = (char *)malloc(strlen(passwd) + 1);
  if (new_passwd == NULL) {
    printf(RED "Mirte:\t" RESET "Memory allocation failed.\n");
    return;
  }
  int new_passwd_i = 0;
  for (int i = 0; i < strlen(passwd); i++) {
    // unsigned char: isalpha/isdigit are undefined for negative values (bytes
    // of non-ASCII characters)
    if (isalpha((unsigned char)passwd[i]) ||
        isdigit((unsigned char)passwd[i]) || passwd[i] == '-' ||
        passwd[i] == '_') {
      new_passwd[new_passwd_i] = passwd[i];
      new_passwd_i++;
    }
  }
  new_passwd[new_passwd_i] = '\0';
  // Never print the password itself: this output can end up in logs (for
  // example of the provisioning service or the web interface).
  printf(GRN "Mirte:\t" RESET
             "The password for \"%s\" is also used for the webpages.\n",
         username);
  // The Wi-Fi hotspot (WPA) needs 8 to 63 characters; only use the password
  // for it as it is, not a changed version the user does not know.
  if (new_passwd_i != strlen(passwd) || new_passwd_i < 8 || new_passwd_i > 63) {
    printf(RED "Mirte:\t" RESET
               "For the Wi-Fi hotspot the password should be 8 to 63 "
               "characters, only letters, digits, - and _:\n" RED
               "Mirte:\t" RESET "the hotspot keeps its old password.\n");
    free(new_passwd);
    return;
  }
  if (!checkDirectory()) {
    printf(RED "Mirte:\t" RESET
               "Mirte home directory does not exist, not storing "
               "password for Wi-Fi.\n");
    free(new_passwd);
    return;
  }
  FILE *file = fopen(wifi_filename, "w");
  if (file == NULL) {
    printf(RED "Mirte:\t" RESET "Could not store the Wi-Fi password.\n");
    free(new_passwd);
    return;
  }
  fprintf(file, "%s", new_passwd);
  fclose(file);
  free(new_passwd);
  printf(GRN "Mirte:\t" RESET
             "The Wi-Fi hotspot uses the new password after the next boot.\n");
}

int checkDirectory() {
  DIR *dir = opendir(wifi_password_folder);
  if (dir) {
    /* Directory exists. */
    closedir(dir);
    return 1;
  } else // ENOENT or any other value
  {
    return 0;
  }
}