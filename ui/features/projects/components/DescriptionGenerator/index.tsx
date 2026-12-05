"use client";
import { Alert, Button, LinearProgress, Stack, TextField, Typography } from "@mui/material";
import { useDescriptionGeneration } from "../../forms/generate-description";

/** Offer a Flash draft and replace the description only after explicit acceptance. */
export function DescriptionGenerator({onSelect,disabled=false}:{onSelect:(description:string)=>void;disabled?:boolean}) {
  const {form,generate,accept,preview,pending,error}=useDescriptionGeneration(onSelect);
  return <Stack spacing={2} sx={{border:1,borderColor:"divider",borderRadius:2,p:2}}>
    <Typography variant="subtitle1">Need help describing your video?</Typography>
    <TextField label="Movie idea" multiline minRows={2} {...form.register("prompt")} disabled={disabled||pending} error={Boolean(form.formState.errors.prompt)} helperText={form.formState.errors.prompt?.message ?? "Start with a rough idea, such as a robot discovering a garden."}/>
    <Button type="button" variant="outlined" onClick={()=>void generate()} disabled={disabled||pending} sx={{alignSelf:"start"}}>{pending?"Generating description…":preview?"Regenerate description":"Generate description"}</Button>
    {pending&&<><LinearProgress/><Typography role="status" variant="body2">Gemini Flash is drafting your description.</Typography></>}
    {error&&<Alert severity="error">{error}</Alert>}
    {preview&&<>
      <TextField label="Generated description preview" value={preview} multiline slotProps={{input:{readOnly:true}}}/>
      <Button type="button" onClick={accept} disabled={disabled||pending} variant="contained">Use this description</Button>
    </>}
    <Typography variant="caption" color="text.secondary">Review the Gemini Flash draft before using it. You can edit it in the Description field before saving.</Typography>
  </Stack>;
}
